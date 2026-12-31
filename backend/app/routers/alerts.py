from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.database import get_db, parse_object_id, serialize_doc
from app.schemas.alert import (
    AlertCreate,
    AlertResolveRequest,
    AlertResponse,
    AlertSeverity,
)
from app.services.risk import get_response_guidance

router = APIRouter(prefix="/api/v1/alerts", tags=["Alerts"])


@router.get("", response_model=list[AlertResponse], summary="List flood alerts")
async def list_alerts(
    is_active: bool | None = Query(default=None),
    severity: AlertSeverity | None = Query(default=None),
    locality_slug: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Any = Depends(get_db),
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if is_active is not None:
        query["is_active"] = is_active
    if severity:
        query["severity"] = severity
    if locality_slug:
        query["locality_slug"] = locality_slug

    docs = (
        await db["alerts"]
        .find(query)
        .sort("created_at", -1)
        .to_list(length=limit)
    )
    return [serialize_doc(doc) for doc in docs]


@router.get("/{alert_id}", response_model=AlertResponse, summary="Get alert by ID")
async def get_alert(alert_id: str, db: Any = Depends(get_db)) -> dict[str, Any]:
    oid = parse_object_id(alert_id, "alert_id")
    doc = await db["alerts"].find_one({"_id": oid})
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert '{alert_id}' not found.",
        )
    return serialize_doc(doc)


@router.post(
    "",
    response_model=AlertResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a locality-specific alert",
)
async def create_alert(
    payload: AlertCreate,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    locality = await db["localities"].find_one({"slug": payload.locality_slug})
    if locality is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Locality '{payload.locality_slug}' not found.",
        )

    recommended_actions = payload.recommended_actions
    response_priority = payload.response_priority
    if not recommended_actions:
        default_priority, default_actions = get_response_guidance(
            payload.severity, locality["name"]
        )
        recommended_actions = default_actions
        if not payload.response_priority:
            response_priority = default_priority

    now = datetime.now(timezone.utc)
    doc = {
        "locality_slug": locality["slug"],
        "locality_name": locality["name"],
        "severity": payload.severity,
        "title": payload.title,
        "message": payload.message,
        "response_priority": response_priority,
        "recommended_actions": recommended_actions,
        "risk_score": payload.risk_score
        if payload.risk_score is not None
        else locality.get("risk_score"),
        "source": payload.source,
        "is_active": True,
        "is_simulated": payload.is_simulated,
        "disclaimer": (
            "Prototype demonstration alert — NOT an official municipal or emergency warning."
        ),
        "resolved_by": None,
        "resolved_at": None,
        "resolution_notes": None,
        "created_at": now,
        "updated_at": now,
    }
    inserted = await db["alerts"].insert_one(doc)
    saved = await db["alerts"].find_one({"_id": inserted.inserted_id})
    return serialize_doc(saved)


@router.patch(
    "/{alert_id}/resolve",
    response_model=AlertResponse,
    summary="Resolve / deactivate an alert",
)
async def resolve_alert(
    alert_id: str,
    payload: AlertResolveRequest,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    oid = parse_object_id(alert_id, "alert_id")
    existing = await db["alerts"].find_one({"_id": oid})
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert '{alert_id}' not found.",
        )

    now = datetime.now(timezone.utc)
    await db["alerts"].update_one(
        {"_id": oid},
        {
            "$set": {
                "is_active": False,
                "resolved_by": payload.resolved_by,
                "resolved_at": now,
                "resolution_notes": payload.resolution_notes,
                "updated_at": now,
            }
        },
    )
    updated = await db["alerts"].find_one({"_id": oid})
    return serialize_doc(updated)


@router.delete(
    "/{alert_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete an alert",
)
async def delete_alert(alert_id: str, db: Any = Depends(get_db)) -> dict[str, Any]:
    oid = parse_object_id(alert_id, "alert_id")
    result = await db["alerts"].delete_one({"_id": oid})
    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert '{alert_id}' not found.",
        )
    return {"deleted": True, "id": alert_id}
