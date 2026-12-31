from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database import get_db, serialize_doc
from app.schemas.prediction import (
    PredictionInput,
    PredictionRecordResponse,
    SimulationRequest,
    SimulationResponse,
)
from app.services.alert_service import maybe_create_auto_alert
from app.services.prediction_client import predict_flood_risk

router = APIRouter(prefix="/api/v1/predictions", tags=["Predictions"])


@router.post(
    "",
    response_model=PredictionRecordResponse,
    summary="Predict waterlogging risk from indicator inputs",
)
async def run_prediction(
    payload: PredictionInput,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    result = await predict_flood_risk(payload)
    now = datetime.now(timezone.utc)

    record = {
        "locality_slug": payload.locality_slug,
        "locality_name": payload.locality_name,
        "inputs": payload.model_dump(),
        "is_simulation": False,
        "auto_alert_id": None,
        "created_at": now,
        **result.model_dump(),
    }
    inserted = await db["predictions"].insert_one(record)
    saved = await db["predictions"].find_one({"_id": inserted.inserted_id})
    return serialize_doc(saved)


@router.post(
    "/locality/{slug}",
    response_model=PredictionRecordResponse,
    summary="Run risk prediction for a stored locality and update its status",
)
async def predict_for_locality(
    slug: str,
    auto_alert: bool = Query(
        default=True,
        description="Automatically create a prototype alert if risk is High or Critical.",
    ),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    locality = await db["localities"].find_one({"slug": slug})
    if locality is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{slug}' not found.",
        )

    pred_input = PredictionInput(
        locality_slug=locality["slug"],
        locality_name=locality["name"],
        rainfall_mm=locality["rainfall_mm"],
        elevation_m=locality["elevation_m"],
        drainage_capacity=locality["drainage_capacity"],
        historical_flood_count=locality["historical_flood_count"],
        verified_incidents_count=locality.get("verified_incidents_count", 0),
        soil_permeability=locality.get("soil_permeability", 0.35),
        is_simulated=locality.get("is_simulated", True),
    )
    result = await predict_flood_risk(pred_input)
    now = datetime.now(timezone.utc)

    await db["localities"].update_one(
        {"slug": slug},
        {
            "$set": {
                "risk_score": result.risk_score,
                "risk_category": result.risk_category,
                "risk_color": result.risk_color,
                "risk_model_source": result.model_source,
                "last_prediction_at": now,
                "updated_at": now,
            }
        },
    )

    alert_id: str | None = None
    if auto_alert:
        alert_id = await maybe_create_auto_alert(
            db,
            locality=locality,
            prediction=result,
            source="auto_prediction",
        )

    record = {
        "locality_slug": locality["slug"],
        "locality_name": locality["name"],
        "inputs": pred_input.model_dump(),
        "is_simulation": False,
        "auto_alert_id": alert_id,
        "created_at": now,
        **result.model_dump(),
    }
    inserted = await db["predictions"].insert_one(record)
    saved = await db["predictions"].find_one({"_id": inserted.inserted_id})
    return serialize_doc(saved)


@router.post(
    "/simulate",
    response_model=SimulationResponse,
    summary="What-If flood simulation (does not modify stored locality data)",
)
async def simulate_what_if(
    payload: SimulationRequest,
    db: Any = Depends(get_db),
) -> SimulationResponse:
    locality = await db["localities"].find_one({"slug": payload.locality_slug})
    if locality is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{payload.locality_slug}' not found.",
        )

    before_input = PredictionInput(
        locality_slug=locality["slug"],
        locality_name=locality["name"],
        rainfall_mm=locality["rainfall_mm"],
        elevation_m=locality["elevation_m"],
        drainage_capacity=locality["drainage_capacity"],
        historical_flood_count=locality["historical_flood_count"],
        verified_incidents_count=locality.get("verified_incidents_count", 0),
        soil_permeability=locality.get("soil_permeability", 0.35),
        is_simulated=True,
    )
    after_input = before_input.model_copy(
        update={
            "rainfall_mm": (
                payload.rainfall_mm
                if payload.rainfall_mm is not None
                else before_input.rainfall_mm
            ),
            "drainage_capacity": (
                payload.drainage_capacity
                if payload.drainage_capacity is not None
                else before_input.drainage_capacity
            ),
            "historical_flood_count": (
                payload.historical_flood_count
                if payload.historical_flood_count is not None
                else before_input.historical_flood_count
            ),
            "soil_permeability": (
                payload.soil_permeability
                if payload.soil_permeability is not None
                else before_input.soil_permeability
            ),
        }
    )

    before_result = await predict_flood_risk(before_input)
    after_result = await predict_flood_risk(after_input)
    now = datetime.now(timezone.utc)

    return SimulationResponse(
        locality_slug=locality["slug"],
        locality_name=locality["name"],
        inputs_before=before_input.model_dump(),
        inputs_after=after_input.model_dump(),
        before=before_result,
        after=after_result,
        delta_score=round(after_result.risk_score - before_result.risk_score, 2),
        category_changed=before_result.risk_category != after_result.risk_category,
        simulated_at=now,
    )


@router.get(
    "/history",
    response_model=list[PredictionRecordResponse],
    summary="List stored prediction records",
)
async def list_prediction_history(
    locality_slug: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Any = Depends(get_db),
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if locality_slug:
        query["locality_slug"] = locality_slug
    docs = (
        await db["predictions"]
        .find(query)
        .sort("created_at", -1)
        .to_list(length=limit)
    )
    return [serialize_doc(doc) for doc in docs]
