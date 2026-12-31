from datetime import datetime, timezone
from typing import Any

from app.schemas.alert import AlertSource
from app.schemas.prediction import PredictionResult


async def maybe_create_auto_alert(
    db: Any,
    *,
    locality: dict[str, Any],
    prediction: PredictionResult,
    source: AlertSource = "auto_prediction",
) -> str | None:
    """
    Create an active alert automatically for High or Critical risk scores
    unless an active alert of the same severity already exists for the locality.
    """
    if prediction.risk_category not in ("High", "Critical"):
        return None

    existing = await db["alerts"].find_one(
        {
            "locality_slug": locality["slug"],
            "is_active": True,
            "severity": prediction.risk_category,
            "source": source,
        }
    )
    if existing is not None:
        return str(existing["_id"])

    now = datetime.now(timezone.utc)
    severity = prediction.risk_category
    doc = {
        "locality_slug": locality["slug"],
        "locality_name": locality["name"],
        "severity": severity,
        "title": f"{severity} Waterlogging Risk — {locality['name']}",
        "message": (
            f"Estimated prototype risk score for {locality['name']} reached "
            f"{prediction.risk_score}/100 ({severity}). "
            "Review drainage status and citizen reports before taking field action."
        ),
        "response_priority": prediction.response_priority,
        "recommended_actions": prediction.recommended_actions,
        "risk_score": prediction.risk_score,
        "source": source,
        "is_active": True,
        "is_simulated": prediction.is_simulated,
        "disclaimer": (
            "Prototype demonstration alert — NOT an official municipal or emergency warning."
        ),
        "resolved_by": None,
        "resolved_at": None,
        "resolution_notes": None,
        "created_at": now,
        "updated_at": now,
    }
    result = await db["alerts"].insert_one(doc)
    return str(result.inserted_id)
