import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)

from app.config import get_settings
from app.database import get_db, parse_object_id, serialize_doc
from app.schemas.prediction import PredictionInput
from app.schemas.report import (
    ReportCreate,
    ReportResponse,
    ReportStatus,
    ReportVerificationRequest,
)
from app.services.alert_service import maybe_create_auto_alert
from app.services.duplicate_check import (
    build_validation_flags,
    find_duplicate_reports,
)
from app.services.prediction_client import predict_flood_risk

router = APIRouter(prefix="/api/v1/reports", tags=["Citizen Reports"])

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


async def _create_report_record(
    db: Any,
    payload: ReportCreate,
) -> dict[str, Any]:
    locality = await db["localities"].find_one({"slug": payload.locality_slug})
    if locality is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Locality '{payload.locality_slug}' not found. "
                "Create or select a valid locality slug first."
            ),
        )

    now = datetime.now(timezone.utc)
    reported_at = payload.reported_at or now
    if reported_at.tzinfo is None:
        reported_at = reported_at.replace(tzinfo=timezone.utc)

    duplicates = await find_duplicate_reports(
        db,
        locality_slug=payload.locality_slug,
        latitude=payload.latitude,
        longitude=payload.longitude,
        reported_at=reported_at,
    )
    flags = build_validation_flags(
        locality=locality,
        latitude=payload.latitude,
        longitude=payload.longitude,
        reported_at=reported_at,
        duplicates=duplicates,
    )

    doc = {
        "locality_slug": locality["slug"],
        "locality_name": locality["name"],
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "location": {
            "type": "Point",
            "coordinates": [payload.longitude, payload.latitude],
        },
        "description": payload.description.strip(),
        "reporter_name": (payload.reporter_name or "Anonymous Citizen").strip(),
        "water_depth_cm": payload.water_depth_cm,
        "photo_url": payload.photo_url,
        "status": "pending",
        "is_simulated": payload.is_simulated,
        "is_potential_duplicate": len(duplicates) > 0,
        "possible_duplicates": [m.model_dump() for m in duplicates],
        "validation_flags": flags,
        "reviewed_by": None,
        "reviewed_at": None,
        "admin_notes": None,
        "incident_history_id": None,
        "reported_at": reported_at,
        "created_at": now,
        "updated_at": now,
    }
    inserted = await db["reports"].insert_one(doc)
    saved = await db["reports"].find_one({"_id": inserted.inserted_id})
    return serialize_doc(saved)


async def _save_uploaded_photo(photo: UploadFile) -> str:
    settings = get_settings()
    filename = photo.filename or "report.jpg"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported file type '{ext}'. Allowed types: "
                f"{', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
            ),
        )

    content = await photo.read()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Uploaded photo exceeds {settings.max_upload_size_mb} MB limit.",
        )

    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest = settings.upload_path / stored_name
    dest.write_bytes(content)
    return f"/uploads/{stored_name}"


@router.post(
    "",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a citizen waterlogging report (JSON)",
)
async def submit_report(
    payload: ReportCreate,
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    return await _create_report_record(db, payload)


@router.post(
    "/upload",
    response_model=ReportResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a citizen report with optional photo upload (multipart/form-data)",
)
async def submit_report_with_photo(
    locality_slug: str = Form(...),
    latitude: float = Form(...),
    longitude: float = Form(...),
    description: str = Form(...),
    reporter_name: str | None = Form(default="Anonymous Citizen"),
    water_depth_cm: float | None = Form(default=None),
    is_simulated: bool = Form(default=False),
    photo: UploadFile | None = File(default=None),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    photo_url: str | None = None
    if photo is not None and photo.filename:
        photo_url = await _save_uploaded_photo(photo)

    payload = ReportCreate(
        locality_slug=locality_slug,
        latitude=latitude,
        longitude=longitude,
        description=description,
        reporter_name=reporter_name,
        water_depth_cm=water_depth_cm,
        photo_url=photo_url,
        is_simulated=is_simulated,
    )
    return await _create_report_record(db, payload)


@router.get(
    "",
    response_model=list[ReportResponse],
    summary="List citizen reports with optional filters",
)
async def list_reports(
    report_status: ReportStatus | None = Query(default=None, alias="status"),
    locality_slug: str | None = Query(default=None),
    potential_duplicate: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Any = Depends(get_db),
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {}
    if report_status:
        query["status"] = report_status
    if locality_slug:
        query["locality_slug"] = locality_slug
    if potential_duplicate is not None:
        query["is_potential_duplicate"] = potential_duplicate

    docs = (
        await db["reports"]
        .find(query)
        .sort("created_at", -1)
        .to_list(length=limit)
    )
    return [serialize_doc(doc) for doc in docs]


@router.get(
    "/{report_id}",
    response_model=ReportResponse,
    summary="Get a single citizen report by ID",
)
async def get_report(report_id: str, db: Any = Depends(get_db)) -> dict[str, Any]:
    oid = parse_object_id(report_id, "report_id")
    doc = await db["reports"].find_one({"_id": oid})
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found.",
        )
    return serialize_doc(doc)


@router.patch(
    "/{report_id}/verify",
    response_model=ReportResponse,
    summary="Admin verify or reject a citizen report",
)
async def verify_or_reject_report(
    report_id: str,
    payload: ReportVerificationRequest,
    recalculate_risk: bool = Query(
        default=True,
        description="When verified, update the locality risk score using the new incident.",
    ),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    oid = parse_object_id(report_id, "report_id")
    report = await db["reports"].find_one({"_id": oid})
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found.",
        )

    now = datetime.now(timezone.utc)
    new_status: ReportStatus = "verified" if payload.action == "verify" else "rejected"
    previous_status = report["status"]
    incident_history_id = report.get("incident_history_id")

    # Adaptive Locality Learning System: log newly verified incidents & update profile
    if new_status == "verified" and previous_status != "verified":
        hist_doc = {
            "locality_slug": report["locality_slug"],
            "locality_name": report["locality_name"],
            "source_type": "verified_report",
            "report_id": str(oid),
            "description": report["description"],
            "water_depth_cm": report.get("water_depth_cm"),
            "latitude": report["latitude"],
            "longitude": report["longitude"],
            "is_simulated": report.get("is_simulated", False),
            "occurred_at": report["reported_at"],
            "recorded_at": now,
        }
        hist_inserted = await db["incident_history"].insert_one(hist_doc)
        incident_history_id = str(hist_inserted.inserted_id)

        locality = await db["localities"].find_one({"slug": report["locality_slug"]})
        if locality is not None:
            new_count = int(locality.get("verified_incidents_count", 0)) + 1
            loc_updates: dict[str, Any] = {
                "verified_incidents_count": new_count,
                "updated_at": now,
            }
            if recalculate_risk:
                pred = await predict_flood_risk(
                    PredictionInput(
                        locality_slug=locality["slug"],
                        locality_name=locality["name"],
                        rainfall_mm=locality["rainfall_mm"],
                        elevation_m=locality["elevation_m"],
                        drainage_capacity=locality["drainage_capacity"],
                        historical_flood_count=locality["historical_flood_count"],
                        verified_incidents_count=new_count,
                        soil_permeability=locality.get("soil_permeability", 0.35),
                        is_simulated=locality.get("is_simulated", True),
                    )
                )
                loc_updates.update(
                    {
                        "risk_score": pred.risk_score,
                        "risk_category": pred.risk_category,
                        "risk_color": pred.risk_color,
                        "risk_model_source": pred.model_source,
                        "last_prediction_at": now,
                    }
                )
                await maybe_create_auto_alert(
                    db,
                    locality=locality,
                    prediction=pred,
                    source="verified_report",
                )
            await db["localities"].update_one(
                {"slug": locality["slug"]}, {"$set": loc_updates}
            )

    await db["reports"].update_one(
        {"_id": oid},
        {
            "$set": {
                "status": new_status,
                "reviewed_by": payload.reviewed_by,
                "reviewed_at": now,
                "admin_notes": payload.admin_notes,
                "incident_history_id": incident_history_id,
                "updated_at": now,
            }
        },
    )
    updated = await db["reports"].find_one({"_id": oid})
    return serialize_doc(updated)


@router.delete(
    "/{report_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a citizen report",
)
async def delete_report(report_id: str, db: Any = Depends(get_db)) -> dict[str, Any]:
    oid = parse_object_id(report_id, "report_id")
    result = await db["reports"].delete_one({"_id": oid})
    if result.deleted_count == 0:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found.",
        )
    return {"deleted": True, "id": report_id}
