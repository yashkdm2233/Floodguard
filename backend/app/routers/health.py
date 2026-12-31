from fastapi import APIRouter

from app.config import get_settings
from app.database import db_manager

router = APIRouter(tags=["System"])


@router.get("/", summary="API root overview")
async def root() -> dict:
    settings = get_settings()
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "docs_url": "/docs",
        "health_url": "/health",
        "endpoints": {
            "dashboard": "/api/v1/dashboard",
            "localities": "/api/v1/localities",
            "localities_geojson": "/api/v1/localities/geojson",
            "predictions": "/api/v1/predictions",
            "what_if_simulation": "/api/v1/predictions/simulate",
            "reports": "/api/v1/reports",
            "reports_with_photo": "/api/v1/reports/upload",
            "alerts": "/api/v1/alerts",
        },
        "prototype_note": (
            "Decision-support prototype. Simulated data and demo risk scores "
            "are clearly labelled and are not official flood warnings."
        ),
    }


@router.get("/health", summary="Health and dependency check")
async def health_check() -> dict:
    settings = get_settings()
    db_ok = await db_manager.ping()
    return {
        "status": "ok" if db_ok else "degraded",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "database": {
            "engine": "MongoDB",
            "name": settings.mongodb_db_name,
            "connected": db_ok,
        },
        "ml_prediction_api": {
            "enabled": settings.ml_api_enabled,
            "url": settings.ml_api_url,
            "fallback_mode": "simulated_fallback",
        },
    }
