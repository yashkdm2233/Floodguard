import logging
from typing import Any

import httpx

from app.config import get_settings
from app.schemas.prediction import PredictionInput, PredictionResult
from app.services.risk import (
    classify_risk,
    estimate_risk_score_fallback,
    get_response_guidance,
    get_risk_color,
)

logger = logging.getLogger("floodguard.prediction")


def _parse_external_response(payload: dict[str, Any]) -> tuple[float, str | None, str]:
    """
    Parse common JSON shapes returned by the ML team's prediction endpoint.

    Accepts:
      - risk_score / score / predicted_risk (0-100)
      - probability (0-1, auto-scaled to 0-100)
      - risk_category / category (optional)
      - model_version (optional)
    """
    raw_score = (
        payload.get("risk_score")
        if payload.get("risk_score") is not None
        else payload.get("score")
    )
    if raw_score is None:
        raw_score = payload.get("predicted_risk")
    if raw_score is None and payload.get("probability") is not None:
        prob = float(payload["probability"])
        raw_score = prob * 100.0 if prob <= 1.0 else prob

    if raw_score is None:
        raise ValueError(
            "ML API response missing numeric score field "
            "('risk_score', 'score', 'predicted_risk', or 'probability')."
        )

    score = float(raw_score)
    if 0.0 <= score <= 1.0 and payload.get("score_scale") == "unit":
        score *= 100.0
    score = round(min(max(score, 0.0), 100.0), 2)

    raw_cat = payload.get("risk_category") or payload.get("category")
    valid_cats = {"Low", "Moderate", "High", "Critical"}
    category = raw_cat if raw_cat in valid_cats else None
    model_version = str(payload.get("model_version") or "ml-api-external")
    return score, category, model_version


async def predict_flood_risk(
    data: PredictionInput,
    *,
    force_fallback: bool = False,
) -> PredictionResult:
    """
    Request a flood risk prediction from the configured ML Prediction API.

    If ML_API_ENABLED is false or the ML server is unavailable, falls back to
    the transparent prototype heuristic and labels the response clearly.
    """
    settings = get_settings()
    locality_label = data.locality_name or data.locality_slug or "selected location"
    ml_error: str | None = None

    if settings.ml_api_enabled and not force_fallback:
        request_body = {
            "locality_slug": data.locality_slug,
            "rainfall_mm": data.rainfall_mm,
            "elevation_m": data.elevation_m,
            "drainage_capacity": data.drainage_capacity,
            "historical_flood_count": data.historical_flood_count,
            "verified_incidents_count": data.verified_incidents_count,
            "soil_permeability": data.soil_permeability,
        }
        try:
            async with httpx.AsyncClient(
                timeout=settings.ml_api_timeout_seconds
            ) as client:
                response = await client.post(settings.ml_api_url, json=request_body)
                response.raise_for_status()
                payload = response.json()

            score, external_category, model_version = _parse_external_response(payload)
            category = external_category or classify_risk(score)
            priority, actions = get_response_guidance(category, locality_label)
            return PredictionResult(
                risk_score=score,
                risk_category=category,
                risk_color=get_risk_color(category),
                response_priority=priority,
                recommended_actions=actions,
                model_source="ml_api",
                model_version=model_version,
                is_simulated=data.is_simulated,
                data_source_label=(
                    "ML Prediction API (with simulated inputs)"
                    if data.is_simulated
                    else "ML Prediction API"
                ),
            )
        except Exception as exc:
            ml_error = str(exc)
            logger.warning(
                "ML Prediction API at '%s' failed (%s). Using simulated fallback.",
                settings.ml_api_url,
                ml_error,
            )

    score = estimate_risk_score_fallback(
        rainfall_mm=data.rainfall_mm,
        elevation_m=data.elevation_m,
        drainage_capacity=data.drainage_capacity,
        historical_flood_count=data.historical_flood_count,
        verified_incidents_count=data.verified_incidents_count,
        soil_permeability=data.soil_permeability,
    )
    category = classify_risk(score)
    priority, actions = get_response_guidance(category, locality_label)
    return PredictionResult(
        risk_score=score,
        risk_category=category,
        risk_color=get_risk_color(category),
        response_priority=priority,
        recommended_actions=actions,
        model_source="simulated_fallback",
        model_version="prototype-heuristic-v1",
        is_simulated=True,
        data_source_label="Simulated Fallback Estimator (ML API not connected)",
        ml_api_error=ml_error,
    )
