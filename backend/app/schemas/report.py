from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ReportStatus = Literal["pending", "verified", "rejected"]


class DuplicateMatch(BaseModel):
    report_id: str
    locality_slug: str
    distance_meters: float
    minutes_apart: float
    description: str
    status: ReportStatus
    reported_at: datetime


class ReportCreate(BaseModel):
    locality_slug: str = Field(..., min_length=2, max_length=80, examples=["kurla-west"])
    latitude: float = Field(..., ge=-90, le=90, examples=[19.0728])
    longitude: float = Field(..., ge=-180, le=180, examples=[72.8799])
    description: str = Field(
        ...,
        min_length=5,
        max_length=1000,
        examples=["Knee-deep waterlogging near Kurla Station West exit."],
    )
    reporter_name: str | None = Field(default="Anonymous Citizen", max_length=100)
    water_depth_cm: float | None = Field(
        default=None, ge=0, le=500, examples=[45.0]
    )
    photo_url: str | None = Field(default=None, max_length=500)
    reported_at: datetime | None = Field(
        default=None,
        description="Defaults to current UTC time when omitted.",
    )
    is_simulated: bool = Field(default=False)


class ReportVerificationRequest(BaseModel):
    action: Literal["verify", "reject"]
    reviewed_by: str = Field(default="admin", min_length=1, max_length=100)
    admin_notes: str | None = Field(default=None, max_length=500)


class ReportResponse(BaseModel):
    id: str
    locality_slug: str
    locality_name: str
    latitude: float
    longitude: float
    description: str
    reporter_name: str | None = None
    water_depth_cm: float | None = None
    photo_url: str | None = None
    status: ReportStatus
    is_simulated: bool = False
    is_potential_duplicate: bool = False
    possible_duplicates: list[DuplicateMatch] = Field(default_factory=list)
    validation_flags: list[str] = Field(default_factory=list)
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    admin_notes: str | None = None
    incident_history_id: str | None = None
    reported_at: datetime
    created_at: datetime
    updated_at: datetime
