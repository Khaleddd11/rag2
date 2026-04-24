from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from openai import AuthenticationError

from .clinical_graph import ClinicalOrchestrator
from .config import DATA_DIR, DISCLAIMER
from .schemas import ClinicalRunResponse, FacilityHit, ResetSessionResponse, SessionSnapshotResponse, TurnRecord

app = FastAPI(title="Clinical Case Copilot", version="0.1.0")
orchestrator = ClinicalOrchestrator()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "clinical-case-copilot"}


@app.get("/api/v1/clinical-cases/sessions/{session_key}", response_model=SessionSnapshotResponse)
def read_session(session_key: str) -> SessionSnapshotResponse:
    note, rows = orchestrator.buffer.snapshot(session_key)
    transcript = [TurnRecord(role=r["role"], content=r["content"], recorded_at=r["recorded_at"]) for r in rows]
    return SessionSnapshotResponse(session_key=session_key, rolling_context_note=note, transcript=transcript)


@app.delete("/api/v1/clinical-cases/sessions/{session_key}", response_model=ResetSessionResponse)
def reset_session(session_key: str) -> ResetSessionResponse:
    cleared = orchestrator.buffer.reset(session_key)
    orchestrator.reset_thread(session_key)
    return ResetSessionResponse(session_key=session_key, reset=cleared)


@app.post("/api/v1/clinical-cases/run", response_model=ClinicalRunResponse)
async def run_case(
    symptom_text: str = Form(...),
    scan_narrative: Optional[str] = Form(None),
    session_key: str = Form("local-session"),
    scan_upload: Optional[UploadFile] = File(None),
) -> ClinicalRunResponse:
    narrative = (scan_narrative or "").strip()
    if scan_upload:
        lowered = symptom_text.lower()
        narrative_ok = bool(narrative) or bool(re.search(r"\b(mri|scan|imaging|radiology)\b", lowered))
        if not narrative_ok:
            raise HTTPException(
                status_code=422,
                detail="Add a short scan narrative or mention MRI/scan in the text when uploading imaging.",
            )

    image_meta = None
    if scan_upload:
        raw = await scan_upload.read()
        mime = scan_upload.content_type or "image/png"
        image_meta = (
            scan_upload.filename or "upload.bin",
            len(raw),
            base64.b64encode(raw).decode("utf-8"),
            mime,
        )

    try:
        payload = orchestrator.run_turn(session_key, symptom_text, narrative or None, image_meta)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid OPENAI_API_KEY. Update clinical-case-agent/.env and restart the API.",
        ) from exc

    facilities = [FacilityHit(**row) for row in payload.get("facility_hits", [])]
    transcript = [
        TurnRecord(role=r["role"], content=r["content"], recorded_at=r["recorded_at"])
        for r in payload.get("transcript", [])
    ]

    return ClinicalRunResponse(
        run_id=payload["run_id"],
        recorded_at=payload["recorded_at"],
        chief_concern_summary=payload["chief_concern_summary"],
        imaging_review_points=payload["imaging_review_points"],
        patient_education_points=payload["patient_education_points"],
        facility_hits=facilities,
        tools_fired=payload.get("tool_flags", {}),
        disclaimer=DISCLAIMER,
        csv_path=payload["csv_path"],
        rolling_context_note=payload.get("rolling_note", ""),
        transcript=transcript,
    )


def ensure_data_dir() -> None:
    Path(DATA_DIR).mkdir(parents=True, exist_ok=True)


ensure_data_dir()
