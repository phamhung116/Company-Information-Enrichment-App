"""Worker process: DB poll loop that claims and orchestrates enrichment jobs.

Each poll iteration:
  1. Claim one PENDING job with FOR UPDATE SKIP LOCKED (T013).
  2. Dispatch to the appropriate orchestrator based on job_type.
  3. Sleep for worker_poll_interval_seconds between iterations.

Adapters are wired here; real adapters require their env settings to be set.
"""

import asyncio
import logging

from app.enrichment.analysis import (
    claim_next_manual_ai_attempt,
    run_current_company_ai_retry,
    run_manual_ai_retry,
)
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
    # Careers and News are ordinary public webpages in this MVP. They use the same
    # SSRF-safe HTTP collector but remain separate source attempts and provenance.
    careers = HttpWebsiteAdapter()
    news = HttpWebsiteAdapter()

    linkedin_actor_ids = [
        settings.apify_actor_id,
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
                ("APIFY_EMPLOYEES_ACTOR_ID", bool(settings.apify_employees_actor_id)),
            )
            if not value
        ]
        logger.info(
            "worker_linkedin_adapter_disabled",
            extra={"reason": "missing_or_disabled_linkedin_config", "missing": missing},
        )

    if settings.gemini_api_key:
        from app.adapters.gemini import GeminiRecoveryAdapter
        recovery = GeminiRecoveryAdapter(settings=settings)
        logger.info("worker_recovery_adapter_enabled")
    else:
        recovery = None
        logger.info(
            "worker_recovery_adapter_disabled",
            extra={"reason": "missing_gemini_api_key"},
        )

    return AdapterSet(
        website=website,
        linkedin=linkedin,
        careers=careers,
        news=news,
        recovery=recovery,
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
            manual_ai_attempt = None
            async with SessionFactory() as session:
                async with session.begin():
                    claimed = await claim_next_job(session)
                    if claimed is None:
                        manual_ai_attempt = await claim_next_manual_ai_attempt(session)

            if claimed is None and manual_ai_attempt is None:
                await asyncio.sleep(settings.worker_poll_interval_seconds)
                continue

            if manual_ai_attempt is not None:
                try:
                    await run_manual_ai_retry(manual_ai_attempt)
                except Exception:
                    logger.exception(
                        "worker_manual_ai_retry_error",
                        extra={"attempt_id": str(manual_ai_attempt.attempt_id)},
                    )
                continue

            # Dispatch based on job type.
            try:
                if claimed.job_type in {JobType.INITIAL, JobType.SOURCE_RETRY}:
                    await orchestrator.run(claimed)
                elif claimed.job_type == JobType.AI_RETRY:
                    await run_current_company_ai_retry(claimed)
                else:
                    # Defensive guard for future job types.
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
