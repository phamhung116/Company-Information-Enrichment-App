"""Worker process: DB poll loop that claims and orchestrates enrichment jobs.

Each poll iteration:
  1. Claim one PENDING job with FOR UPDATE SKIP LOCKED (T013).
  2. Dispatch to the appropriate orchestrator based on job_type.
  3. Sleep for worker_poll_interval_seconds between iterations.

Adapters are wired here; real adapters require their env settings to be set.
"""

import asyncio
import logging


from app.enrichment.orchestrator import AdapterSet, InitialJobOrchestrator
from app.enrichment.queue import claim_next_job
from app.infrastructure.db import SessionFactory, close_database, database_is_ready
from app.infrastructure.settings import get_settings
from app.models.enums import JobType

logger = logging.getLogger("company_enrichment.worker")


def _build_adapter_set(settings) -> AdapterSet:
    """Build the adapter set from settings.

    Real adapters are used when their env settings are configured.
    Fake adapters are the safe fallback for missing config.

    LinkedIn requires APIFY_API_TOKEN + LINKEDIN_ENABLED=true.
    """
    from app.adapters.website import HttpWebsiteAdapter

    website = HttpWebsiteAdapter()
    careers = None  # T033: replace with real implementation
    news = None  # T033: replace with real implementation

    linkedin_actor_ids = [
        settings.apify_actor_id,
        settings.apify_posts_actor_id,
        settings.apify_employees_actor_id,
    ]
    if settings.linkedin_enabled and settings.apify_api_token and all(linkedin_actor_ids):
        from app.adapters.linkedin import ApifyLinkedInAdapter
        from app.infrastructure.linkedin_throttle import LinkedInThrottleCoordinator

        throttle = LinkedInThrottleCoordinator(
            max_concurrency=settings.linkedin_max_concurrency,
            min_interval_seconds=settings.linkedin_min_interval_seconds,
        )
        linkedin = ApifyLinkedInAdapter(throttle=throttle, settings=settings)
        logger.info("worker_linkedin_adapter_enabled")
    else:
        linkedin = None
        missing = [
            name
            for name, value in (
                ("LINKEDIN_ENABLED", settings.linkedin_enabled),
                ("APIFY_API_TOKEN", bool(settings.apify_api_token)),
                ("APIFY_ACTOR_ID", bool(settings.apify_actor_id)),
                ("APIFY_POSTS_ACTOR_ID", bool(settings.apify_posts_actor_id)),
                ("APIFY_EMPLOYEES_ACTOR_ID", bool(settings.apify_employees_actor_id)),
            )
            if not value
        ]
        logger.info(
            "worker_linkedin_adapter_disabled",
            extra={"reason": "missing_or_disabled_linkedin_config", "missing": missing},
        )

    return AdapterSet(
        website=website,
        linkedin=linkedin,
        careers=careers,
        news=news,
    )


async def run() -> None:
    settings = get_settings()
    adapters = _build_adapter_set(settings)
    orchestrator = InitialJobOrchestrator(adapters=adapters)

    logger.info("worker_started")
    try:
        while True:
            if not await database_is_ready():
                logger.warning("worker_database_unavailable")
                await asyncio.sleep(settings.worker_poll_interval_seconds)
                continue

            # Claim one PENDING job.
            async with SessionFactory() as session:
                async with session.begin():
                    claimed = await claim_next_job(session)

            if claimed is None:
                await asyncio.sleep(settings.worker_poll_interval_seconds)
                continue

            # Dispatch based on job type.
            try:
                if claimed.job_type == JobType.INITIAL:
                    await orchestrator.run(claimed)
                else:
                    # SOURCE_RETRY → T037 (retries.py, not yet implemented).
                    logger.warning(
                        "worker_unhandled_job_type",
                        extra={
                            "job_id": str(claimed.job_id),
                            "job_type": claimed.job_type.value,
                        },
                    )
            except Exception:
                logger.exception(
                    "worker_job_error",
                    extra={"job_id": str(claimed.job_id)},
                )
            # No sleep after a successful claim: immediately poll for the next job.

    finally:
        await close_database()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    asyncio.run(run())
