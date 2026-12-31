import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services.alert_service import maybe_create_auto_alert
from app.services.risk import (
    classify_risk,
    estimate_risk_score_fallback,
    get_response_guidance,
    get_risk_color,
)
from app.schemas.prediction import PredictionResult

logger = logging.getLogger("floodguard.seed")

MUMBAI_DEMO_LOCALITIES: list[dict[str, Any]] = [
    {
        "name": "Kurla West",
        "slug": "kurla-west",
        "city": "Mumbai",
        "ward": "L Ward",
        "latitude": 19.0726,
        "longitude": 72.8797,
        "zone_radius_m": 900,
        "description": "Low-lying residential and rail transit zone near Mithi River.",
        "rainfall_mm": 88.0,
        "elevation_m": 3.5,
        "drainage_capacity": 24.0,
        "historical_flood_count": 14,
        "soil_permeability": 0.18,
    },
    {
        "name": "Hindmata (Dadar)",
        "slug": "hindmata-dadar",
        "city": "Mumbai",
        "ward": "F-South Ward",
        "latitude": 19.0110,
        "longitude": 72.8432,
        "zone_radius_m": 750,
        "description": "Historic saucer-shaped depression prone to monsoon waterlogging.",
        "rainfall_mm": 74.0,
        "elevation_m": 4.2,
        "drainage_capacity": 35.0,
        "historical_flood_count": 12,
        "soil_permeability": 0.22,
    },
    {
        "name": "Sion",
        "slug": "sion",
        "city": "Mumbai",
        "ward": "F-North Ward",
        "latitude": 19.0434,
        "longitude": 72.8633,
        "zone_radius_m": 800,
        "description": "Central Mumbai junction with frequent waterlogging along low tracks.",
        "rainfall_mm": 68.0,
        "elevation_m": 4.8,
        "drainage_capacity": 40.0,
        "historical_flood_count": 10,
        "soil_permeability": 0.25,
    },
    {
        "name": "Andheri Subway",
        "slug": "andheri-subway",
        "city": "Mumbai",
        "ward": "K-West Ward",
        "latitude": 19.1197,
        "longitude": 72.8464,
        "zone_radius_m": 650,
        "description": "Key east-west underpass sensitive to intense short-duration rainfall.",
        "rainfall_mm": 78.0,
        "elevation_m": 5.0,
        "drainage_capacity": 28.0,
        "historical_flood_count": 13,
        "soil_permeability": 0.20,
    },
    {
        "name": "Milan Subway (Santacruz)",
        "slug": "milan-subway",
        "city": "Mumbai",
        "ward": "H-West Ward",
        "latitude": 19.0896,
        "longitude": 72.8414,
        "zone_radius_m": 600,
        "description": "Urban underpass connecting Santacruz East and West.",
        "rainfall_mm": 52.0,
        "elevation_m": 6.5,
        "drainage_capacity": 48.0,
        "historical_flood_count": 8,
        "soil_permeability": 0.28,
    },
    {
        "name": "Bandra West",
        "slug": "bandra-west",
        "city": "Mumbai",
        "ward": "H-West Ward",
        "latitude": 19.0596,
        "longitude": 72.8295,
        "zone_radius_m": 950,
        "description": "Coastal residential neighbourhood with moderate drainage capacity.",
        "rainfall_mm": 38.0,
        "elevation_m": 9.0,
        "drainage_capacity": 62.0,
        "historical_flood_count": 4,
        "soil_permeability": 0.35,
    },
    {
        "name": "Colaba",
        "slug": "colaba",
        "city": "Mumbai",
        "ward": "A Ward",
        "latitude": 18.9067,
        "longitude": 72.8147,
        "zone_radius_m": 900,
        "description": "South Mumbai peninsula with relatively upgraded stormwater lines.",
        "rainfall_mm": 28.0,
        "elevation_m": 8.5,
        "drainage_capacity": 70.0,
        "historical_flood_count": 3,
        "soil_permeability": 0.32,
    },
    {
        "name": "Powai",
        "slug": "powai",
        "city": "Mumbai",
        "ward": "S Ward",
        "latitude": 19.1176,
        "longitude": 72.9060,
        "zone_radius_m": 1000,
        "description": "Elevated hillside locality with better natural runoff.",
        "rainfall_mm": 20.0,
        "elevation_m": 24.0,
        "drainage_capacity": 78.0,
        "historical_flood_count": 1,
        "soil_permeability": 0.55,
    },
]


async def seed_demo_data(db: Any) -> dict[str, int]:
    """
    Idempotently seed Mumbai demo localities, initial alerts, and sample reports.
    All seeded values are clearly tagged as simulated prototype data.
    """
    existing_count = await db["localities"].count_documents({})
    if existing_count > 0:
        logger.info("Localities already seeded (%d found); skipping.", existing_count)
        return {"localities": 0, "alerts": 0, "reports": 0, "history": 0}

    now = datetime.now(timezone.utc)
    alerts_created = 0
    history_created = 0

    for item in MUMBAI_DEMO_LOCALITIES:
        score = estimate_risk_score_fallback(
            rainfall_mm=item["rainfall_mm"],
            elevation_m=item["elevation_m"],
            drainage_capacity=item["drainage_capacity"],
            historical_flood_count=item["historical_flood_count"],
            verified_incidents_count=0,
            soil_permeability=item["soil_permeability"],
        )
        category = classify_risk(score)
        priority, actions = get_response_guidance(category, item["name"])

        doc = {
            **item,
            "location": {
                "type": "Point",
                "coordinates": [item["longitude"], item["latitude"]],
            },
            "is_simulated": True,
            "data_source_label": "Simulated Demo Data (Prototype)",
            "risk_score": score,
            "risk_category": category,
            "risk_color": get_risk_color(category),
            "risk_model_source": "simulated_fallback",
            "verified_incidents_count": 0,
            "last_prediction_at": now,
            "created_at": now,
            "updated_at": now,
        }
        await db["localities"].insert_one(doc)

        pred = PredictionResult(
            risk_score=score,
            risk_category=category,
            risk_color=get_risk_color(category),
            response_priority=priority,
            recommended_actions=actions,
            model_source="simulated_fallback",
            model_version="prototype-heuristic-v1",
            is_simulated=True,
            data_source_label="Simulated Demo Data (Prototype)",
        )
        alert_id = await maybe_create_auto_alert(
            db,
            locality=doc,
            prediction=pred,
            source="auto_prediction",
        )
        if alert_id:
            alerts_created += 1

        if item["historical_flood_count"] >= 8:
            await db["incident_history"].insert_one(
                {
                    "locality_slug": item["slug"],
                    "locality_name": item["name"],
                    "source_type": "seeded_history",
                    "report_id": None,
                    "description": (
                        f"Historical demo record: monsoon waterlogging logged in {item['name']} "
                        "(simulated baseline entry)."
                    ),
                    "water_depth_cm": 35.0 if item["historical_flood_count"] >= 12 else 22.0,
                    "latitude": item["latitude"],
                    "longitude": item["longitude"],
                    "is_simulated": True,
                    "occurred_at": now - timedelta(days=45),
                    "recorded_at": now,
                }
            )
            history_created += 1

    # Seed two sample citizen reports (one verified, one pending for admin demo)
    verified_report = {
        "locality_slug": "kurla-west",
        "locality_name": "Kurla West",
        "latitude": 19.0729,
        "longitude": 72.8794,
        "location": {"type": "Point", "coordinates": [72.8794, 19.0729]},
        "description": "Sample demo report: Ankle-to-knee water accumulation outside Kurla West junction.",
        "reporter_name": "Demo Citizen A",
        "water_depth_cm": 38.0,
        "photo_url": None,
        "status": "verified",
        "is_simulated": True,
        "is_potential_duplicate": False,
        "possible_duplicates": [],
        "validation_flags": [],
        "reviewed_by": "demo-admin",
        "reviewed_at": now - timedelta(minutes=25),
        "admin_notes": "Seeded verified incident for prototype demonstration.",
        "incident_history_id": None,
        "reported_at": now - timedelta(minutes=45),
        "created_at": now - timedelta(minutes=45),
        "updated_at": now - timedelta(minutes=25),
    }
    res_verified = await db["reports"].insert_one(verified_report)
    hist_res = await db["incident_history"].insert_one(
        {
            "locality_slug": "kurla-west",
            "locality_name": "Kurla West",
            "source_type": "verified_report",
            "report_id": str(res_verified.inserted_id),
            "description": verified_report["description"],
            "water_depth_cm": verified_report["water_depth_cm"],
            "latitude": verified_report["latitude"],
            "longitude": verified_report["longitude"],
            "is_simulated": True,
            "occurred_at": verified_report["reported_at"],
            "recorded_at": now - timedelta(minutes=25),
        }
    )
    await db["reports"].update_one(
        {"_id": res_verified.inserted_id},
        {"$set": {"incident_history_id": str(hist_res.inserted_id)}},
    )
    await db["localities"].update_one(
        {"slug": "kurla-west"},
        {"$inc": {"verified_incidents_count": 1}},
    )
    history_created += 1

    pending_report = {
        "locality_slug": "andheri-subway",
        "locality_name": "Andheri Subway",
        "latitude": 19.1199,
        "longitude": 72.8461,
        "location": {"type": "Point", "coordinates": [72.8461, 19.1199]},
        "description": "Sample demo report: Slow traffic due to pooling water near subway entrance.",
        "reporter_name": "Demo Citizen B",
        "water_depth_cm": 28.0,
        "photo_url": None,
        "status": "pending",
        "is_simulated": True,
        "is_potential_duplicate": False,
        "possible_duplicates": [],
        "validation_flags": [],
        "reviewed_by": None,
        "reviewed_at": None,
        "admin_notes": None,
        "incident_history_id": None,
        "reported_at": now - timedelta(minutes=15),
        "created_at": now - timedelta(minutes=15),
        "updated_at": now - timedelta(minutes=15),
    }
    await db["reports"].insert_one(pending_report)

    summary = {
        "localities": len(MUMBAI_DEMO_LOCALITIES),
        "alerts": alerts_created,
        "reports": 2,
        "history": history_created,
    }
    logger.info("Seeded FloodGuard demo data: %s", summary)
    return summary
