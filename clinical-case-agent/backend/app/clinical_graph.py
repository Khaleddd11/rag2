from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from .case_archive import CaseArchiver
from .config import DISCLAIMER
from .env_loader import hydrate_environment
from .hospital_lookup import build_hospital_tool
from .transcript_buffer import TranscriptBuffer

hydrate_environment()


class StructuredBrief(BaseModel):
    chief_concern_summary: str = Field(default="", description="Non-diagnostic synopsis of the chief complaint.")
    imaging_review_points: List[str] = Field(
        default_factory=list,
        description="Bullet-style observations about imaging text or uploaded visuals (non-definitive).",
    )
    patient_education_points: List[str] = Field(
        default_factory=list,
        description="General education, red flags, and next-step guidance without prescribing.",
    )


SYSTEM_PROMPT = (
    "You are a clinical support copilot that triages INFORMATION ONLY. "
    "Never diagnose, label a disease definitively, or prescribe treatments or medications. "
    f"Always end visible replies with the exact sentence: {DISCLAIMER} "
    "You may receive symptom text plus an MRI narrative and sometimes an inline image. "
    "Call hospital_search only when the user clearly asks for nearby facilities and supplies a location hint. "
    "Call persist_case_row when the user wants the case saved, you have stable structured content, "
    "or you finished a substantive analysis pass. "
    "Prefer concise bullet reasoning and cite uncertainty explicitly."
)


def _flatten_ai_content(message: AIMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            else:
                parts.append(str(block))
        return "\n".join(part for part in parts if part)
    return str(content)


def _tool_trace(messages: List[Any]) -> Dict[str, bool]:
    fired = {"hospital_search": False, "persist_case_row": False}
    for message in messages:
        if not isinstance(message, AIMessage):
            continue
        for call in getattr(message, "tool_calls", []) or []:
            name = str(call.get("name", "")).lower()
            if name == "hospital_search":
                fired["hospital_search"] = True
            if name == "persist_case_row":
                fired["persist_case_row"] = True
    return fired


def _parse_facilities(messages: List[Any]) -> List[Dict[str, str]]:
    hits: List[Dict[str, str]] = []
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        name = str(getattr(message, "name", "") or "").lower()
        if name != "hospital_search":
            continue
        try:
            payload = json.loads(message.content)
        except Exception:
            continue
        for row in payload.get("hits", [])[:5]:
            if not isinstance(row, dict):
                continue
            title = str(row.get("title") or "Result")
            snippet = str(row.get("snippet") or row.get("body") or "")
            url = str(row.get("href") or row.get("url") or "")
            hits.append({"title": title, "snippet": snippet, "url": url})
    return hits


def _extract_json_blob(text: str) -> Dict[str, Any]:
    try:
        return json.loads(text)
    except Exception:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return {}
        try:
            blob = json.loads(match.group(0))
            return blob if isinstance(blob, dict) else {}
        except Exception:
            return {}


class ClinicalOrchestrator:
    def __init__(self, csv_path: str | None = None) -> None:
        self.archive = CaseArchiver(csv_path)
        self.buffer = TranscriptBuffer()
        self.thread_epoch: Dict[str, int] = {}
        self._graph = None
        self._reasoning_model = None
        self._extract_model = None

    def _ensure_models(self) -> Tuple[ChatOpenAI, ChatOpenAI]:
        if self._reasoning_model is None or self._extract_model is None:
            model_name = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
            extract_name = os.getenv("OPENAI_EXTRACT_MODEL", "gpt-4o-mini")
            self._reasoning_model = ChatOpenAI(model=model_name, temperature=0.2)
            self._extract_model = ChatOpenAI(model=extract_name, temperature=0)
        return self._reasoning_model, self._extract_model

    def _ensure_graph(self) -> Any:
        if self._graph is None:
            reasoning_model, _ = self._ensure_models()
            self._graph = self._compile_graph(self.archive, reasoning_model)
        return self._graph

    def _compile_graph(self, archive: CaseArchiver, reasoning_model: ChatOpenAI) -> Any:
        archiver = archive

        @tool("persist_case_row")
        def persist_case_row(serialized_row: str) -> str:
            """Append a structured JSON object as a CSV row. Keys must match the archiver payload."""
            payload = _extract_json_blob(serialized_row)
            if not payload:
                return json.dumps({"stored": False, "reason": "invalid json"})
            try:
                archiver.append_row(payload)
            except Exception as exc:
                return json.dumps({"stored": False, "reason": str(exc)})
            return json.dumps({"stored": True, "path": archiver.csv_path})

        tools = [build_hospital_tool(), persist_case_row]
        checkpointer = MemorySaver()
        return create_react_agent(
            reasoning_model,
            tools,
            checkpointer=checkpointer,
            prompt=SYSTEM_PROMPT,
        )

    def _thread_handle(self, session_key: str) -> str:
        epoch = self.thread_epoch.get(session_key, 0)
        return f"{session_key}:{epoch}"

    def reset_thread(self, session_key: str) -> None:
        self.thread_epoch[session_key] = self.thread_epoch.get(session_key, 0) + 1

    def _structured_followup(self, assistant_text: str) -> StructuredBrief:
        _, extract_model = self._ensure_models()
        extractor = extract_model.with_structured_output(StructuredBrief)
        instruction = (
            "Extract neutral clinical-education style fields from the assistant reply. "
            "Do not add diagnoses or prescriptions. Keep each bullet conservative."
        )
        return extractor.invoke(
            [
                HumanMessage(
                    content=f"{instruction}\n\nASSISTANT_REPLY:\n{assistant_text}",
                )
            ]
        )

    def run_turn(
        self,
        session_key: str,
        symptom_text: str,
        scan_narrative: Optional[str],
        image_meta: Optional[Tuple[str, int, Optional[str], Optional[str]]],
    ) -> Dict[str, Any]:
        stamp = datetime.now(timezone.utc).isoformat()
        run_id = f"CLN-{uuid.uuid4().hex[:12].upper()}"

        upload_name = ""
        upload_bytes = 0
        image_b64: Optional[str] = None
        mime = "image/png"
        if image_meta:
            upload_name, upload_bytes, image_b64, mime = image_meta

        merged_user = symptom_text.strip()
        if scan_narrative:
            merged_user = f"{merged_user}\nScan narrative: {scan_narrative.strip()}"
        self.buffer.append(session_key, "user", merged_user, stamp)

        blocks: List[Dict[str, Any]] = [
            {
                "type": "text",
                "text": (
                    f"Symptoms / history (required): {symptom_text.strip()}\n"
                    f"MRI or scan narrative (optional): {scan_narrative or 'not provided'}\n"
                    f"Uploaded scan file: {upload_name or 'none'} ({upload_bytes} bytes)\n"
                    "Use tools only when appropriate; otherwise answer directly."
                ),
            }
        ]
        if image_b64:
            blocks.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_b64}"}})

        graph = self._ensure_graph()
        result = graph.invoke(
            {"messages": [HumanMessage(content=blocks)]},
            {"configurable": {"thread_id": self._thread_handle(session_key)}},
        )

        messages = result.get("messages", [])
        assistant_text = ""
        for message in reversed(messages):
            if isinstance(message, AIMessage):
                assistant_text = _flatten_ai_content(message)
                if assistant_text.strip():
                    break

        if not assistant_text.strip():
            assistant_text = DISCLAIMER

        structured = self._structured_followup(assistant_text)
        tool_flags = _tool_trace(messages)
        facilities = _parse_facilities(messages)

        archive_payload = {
            "recorded_at": stamp,
            "run_id": run_id,
            "session_key": session_key,
            "symptom_text": symptom_text.strip(),
            "scan_narrative": (scan_narrative or "").strip(),
            "upload_label": upload_name,
            "bytes_uploaded": upload_bytes,
            "chief_concern_summary": structured.chief_concern_summary or symptom_text.strip(),
            "imaging_review_points": structured.imaging_review_points
            or ["Imaging details were reviewed descriptively; formal radiology read is still required."],
            "patient_education_points": structured.patient_education_points
            or ["Seek urgent in-person evaluation for rapidly worsening neuro deficits, fever with stiff neck, or trauma."],
            "facility_hit_count": len(facilities),
            "tool_flags": tool_flags,
            "disclaimer_line": DISCLAIMER,
        }

        if not tool_flags.get("persist_case_row"):
            self.archive.append_row(archive_payload)

        self.buffer.append(session_key, "assistant", assistant_text, stamp)
        rolling_note, transcript = self.buffer.snapshot(session_key)

        return {
            "run_id": run_id,
            "recorded_at": stamp,
            "chief_concern_summary": archive_payload["chief_concern_summary"],
            "imaging_review_points": archive_payload["imaging_review_points"],
            "patient_education_points": archive_payload["patient_education_points"],
            "facility_hits": facilities,
            "tool_flags": tool_flags,
            "assistant_text": assistant_text,
            "rolling_note": rolling_note,
            "transcript": transcript,
            "csv_path": self.archive.csv_path,
        }
