from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AlertSeverity = Literal["Moderate", "High", "Critical"]
AlertSource = Literal["manual", "auto_prediction", "verified_report"]


class AlertCreate(BaseModel):
    locality_slug: str = Field(..., min_length=2, max_length=80, examples=["kurla-west"])
    severity: AlertSeverity = Field(..., examples=["High"])
    title: str = Field(
        ...,
        min_length=4,
        max_length=160,
        examples=["High Waterlogging Risk — Kurla West"],
    )
    message: str = Field(..., min_length=5, max_length=1000)
    response_priority: str = Field(
        default="Priority 2 — Deploy pumps and inspect drains",
        max_length=200,
    )
    recommended_actions: list[str] = Field(default_factory=list)
    risk_score: float | None = Field(default=None, ge=0, le=100)
    source: AlertSource = "manual"
    is_simulated: bool = True


class AlertResolveRequest(BaseModel):
    resolved_by: str = Field(default="admin", min_length=1, max_length=100)
    resolution_notes: str | None = Field(default=None, max_length=500)


class AlertResponse(BaseModel):
    id: str
    locality_slug: str
    locality_name: str
    severity: AlertSeverity
    title: str
    message: str
    response_priority: str
    recommended_actions: list[str] = Field(default_factory=list)
    risk_score: float | None = None
    source: AlertSource
    is_active: bool = True
    is_simulated: bool = True
    disclaimer: str = (
        "Prototype demonstration alert — NOT an official municipal or emergency warning."
    )
    resolved_by: str | None = None
    resolved_at: datetime | None = None
    resolution_notes: str | None = None
    created_at: datetime
    updated_at: datetime
