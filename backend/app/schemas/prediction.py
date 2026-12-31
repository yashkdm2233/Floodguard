from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.locality import RiskCategory

PROTOTYPE_DISCLAIMER = (
    "Prototype decision-support score only — not proven model accuracy and "
    "not an official public flood warning."
)


class PredictionInput(BaseModel):
    locality_slug: str | None = Field(
        default=None,
        description="Optional locality slug if predicting for a tracked locality.",
    )
    locality_name: str | None = None
    rainfall_mm: float = Field(..., ge=0, le=1000, examples=[68.0])
    elevation_m: float = Field(..., ge=-5, le=2000, examples=[4.2])
    drainage_capacity: float = Field(..., ge=0, le=100, examples=[32.0])
    historical_flood_count: int = Field(default=0, ge=0, examples=[11])
    verified_incidents_count: int = Field(default=0, ge=0, examples=[2])
    soil_permeability: float = Field(default=0.35, ge=0, le=1, examples=[0.2])
    is_simulated: bool = Field(
        default=True,
        description="Labels whether the input indicators are simulated/sample values.",
    )


class PredictionResult(BaseModel):
    risk_score: float = Field(..., ge=0, le=100)
    risk_category: RiskCategory
    risk_color: str
    response_priority: str
    recommended_actions: list[str]
    model_source: Literal["ml_api", "simulated_fallback"]
    model_version: str
    is_simulated: bool
    data_source_label: str
    ml_api_error: str | None = None
    disclaimer: str = PROTOTYPE_DISCLAIMER


class PredictionRecordResponse(PredictionResult):
    id: str
    locality_slug: str | None = None
    locality_name: str | None = None
    inputs: dict
    is_simulation: bool = False
    auto_alert_id: str | None = None
    created_at: datetime


class SimulationRequest(BaseModel):
    locality_slug: str = Field(..., examples=["kurla-west"])
    rainfall_mm: float | None = Field(default=None, ge=0, le=1000, examples=[95.0])
    drainage_capacity: float | None = Field(default=None, ge=0, le=100, examples=[20.0])
    historical_flood_count: int | None = Field(default=None, ge=0)
    soil_permeability: float | None = Field(default=None, ge=0, le=1)


class SimulationResponse(BaseModel):
    locality_slug: str
    locality_name: str
    is_simulation: bool = True
    disclaimer: str = (
        "SIMULATION ONLY — not a real forecast. " + PROTOTYPE_DISCLAIMER
    )
    inputs_before: dict
    inputs_after: dict
    before: PredictionResult
    after: PredictionResult
    delta_score: float
    category_changed: bool
    simulated_at: datetime
