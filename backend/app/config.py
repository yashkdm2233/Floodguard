from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = "FloodGuard AI Backend"
    app_version: str = "0.1.0"
    app_env: str = "development"
    debug: bool = True
    cors_origins: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    # MongoDB
    mongodb_uri: str = "mongodb://localhost:27017"
    mongodb_db_name: str = "floodguard"
    mongodb_connect_timeout_ms: int = 5000
    seed_demo_data: bool = True

    # External ML Prediction API
    ml_api_enabled: bool = False
    ml_api_url: str = "http://localhost:8001/predict"
    ml_api_timeout_seconds: float = 5.0

    # Citizen reports & duplicate detection
    upload_dir: str = "uploads"
    max_upload_size_mb: int = 5
    duplicate_radius_meters: float = 300.0
    duplicate_window_minutes: int = 120

    @property
    def cors_origins_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["*"]

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = BACKEND_DIR / path
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
