from pydantic import BaseModel, Field

from app.schemas.alert import AlertResponse
from app.schemas.locality import LocalityResponse, RiskCategory
from app.schemas.report import ReportResponse


class DashboardSummary(BaseModel):
    total_localities: int
    simulated_localities_count: int
    risk_counts: dict[RiskCategory, int]
    active_alerts_count: int
    total_reports_count: int
    pending_reports_count: int
    verified_reports_count: int
    rejected_reports_count: int
    ml_api_enabled: bool
    ml_api_url: str
    high_risk_localities: list[LocalityResponse] = Field(default_factory=list)
    active_alerts: list[AlertResponse] = Field(default_factory=list)
    recent_reports: list[ReportResponse] = Field(default_factory=list)
    prototype_notice: str = (
        "FloodGuard AI prototype: sample/simulated values are clearly labelled. "
        "Demo risk scores and alerts are for decision-support demonstration only."
    )
