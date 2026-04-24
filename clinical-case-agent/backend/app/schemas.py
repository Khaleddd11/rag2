from typing import Dict, List, Literal

from pydantic import BaseModel, Field


class FacilityHit(BaseModel):
    title: str
    snippet: str
    url: str = ""


class TurnRecord(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    recorded_at: str


class ClinicalRunResponse(BaseModel):
    run_id: str
    recorded_at: str
    chief_concern_summary: str
    imaging_review_points: List[str] = Field(default_factory=list)
    patient_education_points: List[str] = Field(default_factory=list)
    facility_hits: List[FacilityHit] = Field(default_factory=list)
    tools_fired: Dict[str, bool] = Field(default_factory=dict)
    disclaimer: str
    csv_path: str
    rolling_context_note: str
    transcript: List[TurnRecord] = Field(default_factory=list)


class SessionSnapshotResponse(BaseModel):
    session_key: str
    rolling_context_note: str
    transcript: List[TurnRecord] = Field(default_factory=list)


class ResetSessionResponse(BaseModel):
    session_key: str
    reset: bool
