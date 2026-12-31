from typing import Any

from fastapi import APIRouter, Depends

from app.config import get_settings
from app.database import get_db, serialize_doc
from app.schemas.dashboard import DashboardSummary
from app.schemas.locality import RiskCategory

router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard"])


@router.get("", response_model=DashboardSummary, summary="Main dashboard summary")
async def get_dashboard_summary(db: Any = Depends(get_db)) -> DashboardSummary:
    settings = get_settings()

    localities = await db["localities"].find({}).to_list(length=500)
    risk_counts: dict[RiskCategory, int] = {
        "Low": 0,
        "Moderate": 0,
        "High": 0,
        "Critical": 0,
    }
    simulated_count = 0
    for loc in localities:
        if loc.get("is_simulated", True):
            simulated_count += 1
        category = loc.get("risk_category")
        if category in risk_counts:
            risk_counts[category] += 1

    high_risk_docs = (
        await db["localities"]
        .find({"risk_category": {"$in": ["High", "Critical"]}})
        .sort("risk_score", -1)
        .to_list(length=20)
    )
    active_alert_docs = (
        await db["alerts"]
        .find({"is_active": True})
        .sort("created_at", -1)
        .to_list(length=20)
    )
    recent_report_docs = (
        await db["reports"]
        .find({})
        .sort("created_at", -1)
        .to_list(length=10)
    )

    active_alerts_count = await db["alerts"].count_documents({"is_active": True})
    total_reports_count = await db["reports"].count_documents({})
    pending_reports_count = await db["reports"].count_documents({"status": "pending"})
    verified_reports_count = await db["reports"].count_documents({"status": "verified"})
    rejected_reports_count = await db["reports"].count_documents({"status": "rejected"})

    return DashboardSummary(
        total_localities=len(localities),
        simulated_localities_count=simulated_count,
        risk_counts=risk_counts,
        active_alerts_count=active_alerts_count,
        total_reports_count=total_reports_count,
        pending_reports_count=pending_reports_count,
        verified_reports_count=verified_reports_count,
        rejected_reports_count=rejected_reports_count,
        ml_api_enabled=settings.ml_api_enabled,
        ml_api_url=settings.ml_api_url,
        high_risk_localities=[serialize_doc(d) for d in high_risk_docs],
        active_alerts=[serialize_doc(d) for d in active_alert_docs],
        recent_reports=[serialize_doc(d) for d in recent_report_docs],
    )
