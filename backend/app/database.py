import logging
from typing import Any

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo import ASCENDING, DESCENDING, GEOSPHERE, AsyncMongoClient
from pymongo.errors import PyMongoError

from app.config import get_settings

logger = logging.getLogger("floodguard.database")


class DatabaseManager:
    """Manages the async MongoDB connection lifecycle."""

    def __init__(self) -> None:
        self.client: AsyncMongoClient | None = None
        self.db: Any | None = None
        self.connected: bool = False

    async def connect(self) -> bool:
        settings = get_settings()
        try:
            self.client = AsyncMongoClient(
                settings.mongodb_uri,
                serverSelectionTimeoutMS=settings.mongodb_connect_timeout_ms,
                tz_aware=True,
            )
            self.db = self.client[settings.mongodb_db_name]
            await self.db.command("ping")
            self.connected = True
            await self.ensure_indexes()
            logger.info(
                "Connected to MongoDB database '%s'.",
                settings.mongodb_db_name,
            )
            return True
        except PyMongoError as exc:
            self.connected = False
            logger.warning(
                "Could not connect to MongoDB at '%s': %s. "
                "Start MongoDB or update MONGODB_URI in backend/.env.",
                settings.mongodb_uri,
                exc,
            )
            return False

    async def disconnect(self) -> None:
        if self.client is not None:
            await self.client.close()
        self.client = None
        self.db = None
        self.connected = False
        logger.info("Disconnected from MongoDB.")

    async def ping(self) -> bool:
        if self.db is None:
            return False
        try:
            await self.db.command("ping")
            self.connected = True
            return True
        except PyMongoError:
            self.connected = False
            return False

    async def ensure_indexes(self) -> None:
        if self.db is None:
            return

        await self.db["localities"].create_index([("slug", ASCENDING)], unique=True)
        await self.db["localities"].create_index([("location", GEOSPHERE)])
        await self.db["localities"].create_index([("risk_category", ASCENDING)])

        await self.db["predictions"].create_index(
            [("locality_slug", ASCENDING), ("created_at", DESCENDING)]
        )

        await self.db["reports"].create_index([("location", GEOSPHERE)])
        await self.db["reports"].create_index(
            [("status", ASCENDING), ("created_at", DESCENDING)]
        )
        await self.db["reports"].create_index(
            [("locality_slug", ASCENDING), ("created_at", DESCENDING)]
        )

        await self.db["alerts"].create_index(
            [("is_active", ASCENDING), ("created_at", DESCENDING)]
        )
        await self.db["alerts"].create_index(
            [("locality_slug", ASCENDING), ("is_active", ASCENDING)]
        )

        await self.db["incident_history"].create_index(
            [("locality_slug", ASCENDING), ("occurred_at", DESCENDING)]
        )


db_manager = DatabaseManager()


async def get_db() -> Any:
    """FastAPI dependency returning the active MongoDB database handle."""
    if db_manager.db is None or not db_manager.connected:
        connected = await db_manager.ping()
        if not connected:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "MongoDB is unavailable. Verify MongoDB is running and "
                    "MONGODB_URI in backend/.env is configured correctly."
                ),
            )
    return db_manager.db


def parse_object_id(value: str, label: str = "id") -> ObjectId:
    """Parse a hex ObjectId string or raise a clean HTTP 400 error."""
    if not ObjectId.is_valid(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label}: '{value}' is not a valid MongoDB ObjectId.",
        )
    return ObjectId(value)


def serialize_doc(doc: dict[str, Any] | None) -> dict[str, Any] | None:
    """Convert a MongoDB document's ObjectId '_id' into a string 'id'."""
    if doc is None:
        return None
    out = dict(doc)
    raw_id = out.pop("_id", None)
    if raw_id is not None:
        out["id"] = str(raw_id)
    return out
