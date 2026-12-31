import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import db_manager
from app.routers import alerts, dashboard, health, localities, predictions, reports
from app.services.seed import seed_demo_data

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("floodguard.main")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    connected = await db_manager.connect()
    if connected and settings.seed_demo_data and db_manager.db is not None:
        try:
            await seed_demo_data(db_manager.db)
        except Exception as exc:
            logger.warning("Demo data seeding failed: %s", exc)
    yield
    await db_manager.disconnect()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Backend API for **FloodGuard AI** — hyperlocal urban waterlogging "
            "prediction and response prototype.\n\n"
            "> **Prototype notice:** Simulated inputs, fallback risk scores, and "
            "alerts are clearly labelled. Do not treat demo scores as proven model "
            "accuracy or official flood warnings."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Serve uploaded citizen report photos
    app.mount(
        "/uploads",
        StaticFiles(directory=str(settings.upload_path)),
        name="uploads",
    )

    app.include_router(health.router)
    app.include_router(dashboard.router)
    app.include_router(localities.router)
    app.include_router(predictions.router)
    app.include_router(reports.router)
    app.include_router(alerts.router)

    return app


app = create_app()
