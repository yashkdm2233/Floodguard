import math
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings
from app.schemas.report import DuplicateMatch


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance between two WGS84 coordinates in meters."""
    radius = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return radius * c


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def find_duplicate_reports(
    db: Any,
    *,
    locality_slug: str,
    latitude: float,
    longitude: float,
    reported_at: datetime,
    exclude_report_id: Any | None = None,
) -> list[DuplicateMatch]:
    """
    Detect likely duplicate citizen reports using locality, proximity, and time window.
    """
    settings = get_settings()
    reported_utc = _ensure_utc(reported_at)
    window = timedelta(minutes=settings.duplicate_window_minutes)
    window_start = reported_utc - window
    window_end = reported_utc + window

    query: dict[str, Any] = {
        "locality_slug": locality_slug,
        "status": {"$in": ["pending", "verified"]},
        "reported_at": {"$gte": window_start, "$lte": window_end},
    }
    if exclude_report_id is not None:
        query["_id"] = {"$ne": exclude_report_id}

    cursor = db["reports"].find(query)
    candidates = await cursor.to_list(length=100)

    matches: list[DuplicateMatch] = []
    for doc in candidates:
        dist = haversine_meters(
            latitude,
            longitude,
            float(doc["latitude"]),
            float(doc["longitude"]),
        )
        if dist <= settings.duplicate_radius_meters:
            candidate_time = _ensure_utc(doc["reported_at"])
            minutes_apart = abs((reported_utc - candidate_time).total_seconds()) / 60.0
            matches.append(
                DuplicateMatch(
                    report_id=str(doc["_id"]),
                    locality_slug=doc["locality_slug"],
                    distance_meters=round(dist, 1),
                    minutes_apart=round(minutes_apart, 1),
                    description=doc["description"],
                    status=doc["status"],
                    reported_at=candidate_time,
                )
            )

    matches.sort(key=lambda m: (m.distance_meters, m.minutes_apart))
    return matches


def build_validation_flags(
    *,
    locality: dict[str, Any],
    latitude: float,
    longitude: float,
    reported_at: datetime,
    duplicates: list[DuplicateMatch],
) -> list[str]:
    """Generate human-readable verification checks for admin review."""
    flags: list[str] = []
    if duplicates:
        flags.append(
            f"potential_duplicate: {len(duplicates)} nearby report(s) within time window"
        )

    distance_from_center = haversine_meters(
        latitude,
        longitude,
        float(locality["latitude"]),
        float(locality["longitude"]),
    )
    max_expected = max(float(locality.get("zone_radius_m", 800)) * 2.5, 2500.0)
    if distance_from_center > max_expected:
        flags.append(
            f"location_outside_zone: {round(distance_from_center)}m from {locality['name']} center"
        )

    now = datetime.now(timezone.utc)
    if _ensure_utc(reported_at) > now + timedelta(minutes=15):
        flags.append("future_timestamp: reported_at is in the future")

    return flags
