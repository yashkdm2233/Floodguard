from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

RiskCategory = Literal["Low", "Moderate", "High", "Critical"]


class GeoPoint(BaseModel):
    """GeoJSON Point stored in MongoDB with [longitude, latitude] ordering."""

    type: Literal["Point"] = "Point"
    coordinates: tuple[float, float] = Field(
        ...,
        description="[longitude, latitude] in WGS84 degrees",
    )


class LocalityBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120, examples=["Kurla West"])
    slug: str = Field(
        ...,
        min_length=2,
        max_length=80,
        pattern=r"^[a-z0-9-]+$",
        examples=["kurla-west"],
    )
    city: str = Field(default="Mumbai", max_length=80)
    ward: str | None = Field(default=None, max_length=40, examples=["L Ward"])
    latitude: float = Field(..., ge=-90, le=90, examples=[19.0726])
    longitude: float = Field(..., ge=-180, le=180, examples=[72.8797])
    zone_radius_m: int = Field(
        default=800,
        ge=100,
        le=10000,
        description="Approximate radius in meters for Leaflet circle overlays.",
    )
    description: str | None = Field(default=None, max_length=500)

    # Flood risk input indicators
    rainfall_mm: float = Field(
        ..., ge=0, le=1000, description="Recent/forecast rainfall intensity (mm/hr)."
    )
    elevation_m: float = Field(
        ..., ge=-5, le=2000, description="Average locality elevation above sea level (m)."
    )
    drainage_capacity: float = Field(
        ...,
        ge=0,
        le=100,
        description="Drainage effectiveness score (0 = severely blocked, 100 = optimal).",
    )
    historical_flood_count: int = Field(
        default=0,
        ge=0,
        description="Count of recorded historical waterlogging events.",
    )
    soil_permeability: float = Field(
        default=0.35,
        ge=0,
        le=1,
        description="Surface absorption factor (0 = impermeable concrete, 1 = open soil).",
    )

    # Clear prototype data labelling (per development plan)
    is_simulated: bool = Field(
        default=True,
        description="True when indicator values are sample/simulated demo inputs.",
    )
    data_source_label: str = Field(
        default="Simulated Demo Data (Prototype)",
        max_length=160,
    )


class LocalityCreate(LocalityBase):
    pass


class LocalityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    city: str | None = Field(default=None, max_length=80)
    ward: str | None = Field(default=None, max_length=40)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    zone_radius_m: int | None = Field(default=None, ge=100, le=10000)
    description: str | None = Field(default=None, max_length=500)
    rainfall_mm: float | None = Field(default=None, ge=0, le=1000)
    elevation_m: float | None = Field(default=None, ge=-5, le=2000)
    drainage_capacity: float | None = Field(default=None, ge=0, le=100)
    historical_flood_count: int | None = Field(default=None, ge=0)
    soil_permeability: float | None = Field(default=None, ge=0, le=1)
    is_simulated: bool | None = None
    data_source_label: str | None = Field(default=None, max_length=160)


class LocalityResponse(LocalityBase):
    id: str
    location: GeoPoint
    risk_score: float | None = Field(default=None, ge=0, le=100)
    risk_category: RiskCategory | None = None
    risk_color: str = "#64748b"
    risk_model_source: str | None = None
    verified_incidents_count: int = 0
    last_prediction_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class IncidentHistoryResponse(BaseModel):
    id: str
    locality_slug: str
    locality_name: str
    source_type: Literal["verified_report", "seeded_history", "manual"]
    report_id: str | None = None
    description: str
    water_depth_cm: float | None = None
    latitude: float
    longitude: float
    is_simulated: bool = True
    occurred_at: datetime
    recorded_at: datetime
