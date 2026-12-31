"""Standalone script to seed FloodGuard AI demo data into MongoDB."""

import asyncio
import logging

from app.database import db_manager
from app.services.seed import seed_demo_data

logging.basicConfig(level=logging.INFO)


async def main() -> None:
    connected = await db_manager.connect()
    if not connected or db_manager.db is None:
        raise SystemExit(
            "Failed to connect to MongoDB. Check MONGODB_URI in backend/.env."
        )
    try:
        summary = await seed_demo_data(db_manager.db)
        print("Seed complete:", summary)
    finally:
        await db_manager.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
