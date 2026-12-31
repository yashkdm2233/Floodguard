import re
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.errors import DuplicateKeyError

from app.database import get_db, serialize_doc
from app.schemas.locality import (
    IncidentHistoryResponse,
    LocalityCreate,
    LocalityResponse,
    LocalityUpdate,
    RiskCategory,
)
from app.schemas.prediction import PredictionInput
from app.services.prediction_client import predict_flood_risk

router = APIRouter(prefix="/api/v1/localities", tags=["Localities"])


@router.get("", response_model=list[LocalityResponse], summary="List monitored localities")
async def list_localities(
    city: str | None = Query(default=None, description="Filter by city name"),
    risk_category: RiskCategory | None = Query(default=None),
    search: str | None = Query(default=None, description="Case-insensitive name search"),
    db: Any = Depends(get_db),
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if city:
        query["city"] = {"$regex": f"^{re.escape(city)}$", "$options": "i"}
    if risk_category:
        query["risk_category"] = risk_category
    if search:
        query["name"] = {"$regex": re.escape(search), "$options": "i"}

    cursor = db["localities"].find(query).sort("risk_score", -1)
    docs = await cursor.to_list(length=500)
    return [serialize_doc(doc) for doc in docs]


@router.get("/geojson", summary="GeoJSON FeatureCollection for Leaflet map")
async def get_localities_geojson(db: Any = Depends(get_db)) -> dict[str, Any]:
    docs = await db["localities"].find({}).to_list(length=500)
    features = []
    for doc in docs:
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [doc["longitude"], doc["latitude"]],
                },
                "properties": {
                    "id": str(doc["_id"]),
                    "slug": doc["slug"],
                    "name": doc["name"],
                    "city": doc["city"],
                    "ward": doc.get("ward"),
                    "zone_radius_m": doc.get("zone_radius_m", 800),
                    "rainfall_mm": doc["rainfall_mm"],
                    "elevation_m": doc["elevation_m"],
                    "drainage_capacity": doc["drainage_capacity"],
                    "historical_flood_count": doc["historical_flood_count"],
                    "verified_incidents_count": doc.get("verified_incidents_count", 0),
                    "risk_score": doc.get("risk_score"),
                    "risk_category": doc.get("risk_category"),
                    "risk_color": doc.get("risk_color", "#64748b"),
                    "is_simulated": doc.get("is_simulated", True),
                    "data_source_label": doc.get("data_source_label"),
                },
            }
        )
    return {"type": "FeatureCollection", "features": features}


@router.get("/{slug}", response_model=LocalityResponse, summary="Get locality by slug")
async def get_locality(slug: str, db: Any = Depends(get_db)) -> dict[str, Any]:
    doc = await db["localities"].find_one({"slug": slug})
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{slug}' not found.",
        )
    return serialize_doc(doc)


@router.post(
    "",
    response_model=LocalityResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new monitored locality",
)
async def create_locality(
    payload: LocalityCreate,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    pred = await predict_flood_risk(
        PredictionInput(
            locality_slug=payload.slug,
            locality_name=payload.name,
            rainfall_mm=payload.rainfall_mm,
            elevation_m=payload.elevation_m,
            drainage_capacity=payload.drainage_capacity,
            historical_flood_count=payload.historical_flood_count,
            verified_incidents_count=0,
            soil_permeability=payload.soil_permeability,
            is_simulated=payload.is_simulated,
        )
    )

    doc = {
        **payload.model_dump(),
        "location": {
            "type": "Point",
            "coordinates": [payload.longitude, payload.latitude],
        },
        "risk_score": pred.risk_score,
        "risk_category": pred.risk_category,
        "risk_color": pred.risk_color,
        "risk_model_source": pred.model_source,
        "verified_incidents_count": 0,
        "last_prediction_at": now,
        "created_at": now,
        "updated_at": now,
    }
    try:
        result = await db["localities"].insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A locality with slug '{payload.slug}' already exists.",
        )
    created = await db["localities"].find_one({"_id": result.inserted_id})
    return serialize_doc(created)


@router.patch(
    "/{slug}",
    response_model=LocalityResponse,
    summary="Update locality details or indicators",
)
async def update_locality(
    slug: str,
    payload: LocalityUpdate,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    existing = await db["localities"].find_one({"slug": slug})
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{slug}' not found.",
        )

    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        return serialize_doc(existing)

    lat = updates.get("latitude", existing["latitude"])
    lon = updates.get("longitude", existing["longitude"])
    if "latitude" in updates or "longitude" in updates:
        updates["location"] = {"type": "Point", "coordinates": [lon, lat]}

    updates["updated_at"] = datetime.now(timezone.utc)
    await db["localities"].update_one({"slug": slug}, {"$set": updates})
    updated = await db["localities"].find_one({"slug": slug})
    return serialize_doc(updated)


@router.delete(
    "/{slug}",
    status_code=status.HTTP_200_OK,
    summary="Delete a monitored locality",
)
async def delete_locality(slug: str, db: Any = Depends(get_db)) -> dict[str, Any]:
    result = await db["localities"].delete_one({"slug": slug})
    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{slug}' not found.",
        )
    return {"deleted": True, "slug": slug}


@router.get(
    "/{slug}/history",
    response_model=list[IncidentHistoryResponse],
    summary="Get verified incident history for a locality (Adaptive Locality Learning)",
)
async def get_locality_history(
    slug: str,
    limit: int = Query(default=50, ge=1, le=200),
    db: Any = Depends(get_db),
) -> list[dict[str, Any]]:
    locality = await db["localities"].find_one({"slug": slug})
    if locality is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{slug}' not found.",
        )

    cursor = (
        db["incident_history"]
        .find({"locality_slug": slug})
        .sort("occurred_at", -1)
    )
    docs = await cursor.to_list(length=limit)
    return [serialize_doc(doc) for doc in docs]
