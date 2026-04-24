import json
from typing import Any, Dict, List

from langchain_core.tools import tool


def _safe_ddgs(query: str, max_results: int = 6) -> List[Dict[str, Any]]:
    try:
        from duckduckgo_search import DDGS
    except Exception as exc:  # pragma: no cover - import guard
        return [{"error": f"duckduckgo_search unavailable: {exc}"}]

    rows: List[Dict[str, Any]] = []
    try:
        with DDGS() as client:
            for hit in client.text(query, max_results=max_results):
                rows.append(
                    {
                        "title": hit.get("title", ""),
                        "href": hit.get("href", ""),
                        "snippet": hit.get("body", ""),
                    }
                )
    except Exception as exc:
        return [{"error": str(exc)}]
    return rows


def build_hospital_tool() -> Any:
    @tool("hospital_search")
    def hospital_search(clinical_focus: str, location_hint: str) -> str:
        """Locate hospitals or specialty clinics using open web search (no diagnosis).

        Use when the user explicitly wants nearby facilities or travel-to-care guidance.
        Args:
            clinical_focus: symptoms or specialty keywords (not a definitive label).
            location_hint: city, region, or neighborhood text from the user.
        """
        focus = (clinical_focus or "").strip()
        place = (location_hint or "").strip()
        query = f"hospital clinic emergency {focus} near {place}".strip()
        payload = {"query": query, "hits": _safe_ddgs(query)}
        return json.dumps(payload, ensure_ascii=False)

    return hospital_search
