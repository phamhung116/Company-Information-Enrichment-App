import asyncio
import logging

from app.infrastructure.db import close_database, database_is_ready
from app.infrastructure.settings import get_settings

logger = logging.getLogger("company_enrichment.worker")


async def run() -> None:
    settings = get_settings()
    logger.info("worker_started")
    try:
        while True:
            if not await database_is_ready():
                logger.warning("worker_database_unavailable")
            # Enrichment claiming/orchestration is intentionally added in its dedicated phase.
            # This process is present now so Compose and runtime boundaries remain stable.
            await asyncio.sleep(settings.worker_poll_interval_seconds)
    finally:
        await close_database()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    asyncio.run(run())
