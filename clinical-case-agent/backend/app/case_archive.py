import csv
import json
import os
from typing import Any, Dict, List

from .config import DATA_DIR, CSV_FILENAME


class CaseArchiver:
    """Append-only CSV sink with a column layout that differs from common class templates."""

    def __init__(self, csv_path: str | None = None) -> None:
        self.csv_path = str(csv_path or (DATA_DIR / CSV_FILENAME))
        os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
        if not os.path.exists(self.csv_path):
            with open(self.csv_path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(
                    [
                        "recorded_at",
                        "run_id",
                        "session_key",
                        "symptom_text",
                        "scan_narrative",
                        "upload_label",
                        "bytes_uploaded",
                        "chief_concern_summary",
                        "imaging_review_points",
                        "education_points",
                        "facility_hit_count",
                        "tool_flags_json",
                        "disclaimer_line",
                    ]
                )

    def append_row(self, payload: Dict[str, Any]) -> None:
        imaging_points: List[str] = list(payload.get("imaging_review_points") or [])
        education_points: List[str] = list(payload.get("patient_education_points") or [])
        tool_flags = payload.get("tool_flags") or {}
        with open(self.csv_path, "a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(
                [
                    payload.get("recorded_at", ""),
                    payload.get("run_id", ""),
                    payload.get("session_key", ""),
                    payload.get("symptom_text", ""),
                    payload.get("scan_narrative", ""),
                    payload.get("upload_label", ""),
                    int(payload.get("bytes_uploaded") or 0),
                    payload.get("chief_concern_summary", ""),
                    " | ".join(imaging_points),
                    " | ".join(education_points),
                    int(payload.get("facility_hit_count") or 0),
                    json.dumps(tool_flags, ensure_ascii=False),
                    payload.get("disclaimer_line", ""),
                ]
            )
