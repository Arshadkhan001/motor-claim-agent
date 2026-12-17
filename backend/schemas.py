"""Data shapes. Pydantic validates the LLM's JSON so bad output can't break the agent."""
from typing import Literal, Optional
from pydantic import BaseModel, Field

IncidentType = Literal[
    "accident", "theft", "fire", "natural_disaster",
    "vandalism", "third_party_liability", "other",
]


class ExtractedClaim(BaseModel):
    policy_number: Optional[str] = None
    claimant_name: Optional[str] = None
    vehicle_reg: Optional[str] = None
    incident_date: Optional[str] = None          # YYYY-MM-DD
    incident_type: Optional[IncidentType] = None
    location: Optional[str] = None
    estimated_amount: Optional[float] = Field(default=None, ge=0, allow_inf_nan=False)
    damage_summary: Optional[str] = None
    police_report_present: bool = False
    documents_summary: list[str] = Field(default_factory=list)
    inconsistencies: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0, ge=0, le=1)


class ReviewIn(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=2000)
