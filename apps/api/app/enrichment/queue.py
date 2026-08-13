"""PostgreSQL durable job queue with FOR UPDATE SKIP LOCKED.

Provides:
  - claim_next_job(): atomically claim one PENDING job → ENRICHING
  - finish_job_done(): mark job DONE and update company
  - finish_job_failed(): mark job FAILED
  - resolve_manual_ai_done(): sole FAILED → DONE resolution after valid manual AI attempt

All state transitions are final for source work. A job is never reopened for
source work after reaching ENRICHING or any terminal state.

See: specs/001-company-enrichment-mvp/data-model.md §Exact job transitions
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import EnrichmentStatus, JobType, RetryOutcome
from app.models.tables import Company, EnrichmentJob

logger = logging.getLogger("company_enrichment.enrichment.queue")


# ---------------------------------------------------------------------------
# Claim result
# ---------------------------------------------------------------------------


@dataclass
class ClaimedJob:
    """A job that has been atomically moved from PENDING → ENRICHING."""

    job_id: uuid.UUID
    company_id: uuid.UUID
    job_type: JobType
    prompt_snapshot: str
    prompt_version: int
    parent_job_id: uuid.UUID | None
    selected_retry_sources: list[str]
    baseline_assessment_id: uuid.UUID | None
    created_by_user_id: uuid.UUID


# ---------------------------------------------------------------------------
# Queue operations
# ---------------------------------------------------------------------------


async def claim_next_job(session: AsyncSession) -> ClaimedJob | None:
    """Atomically claim the oldest PENDING enrichment job.

    Uses FOR UPDATE SKIP LOCKED so multiple workers can call this concurrently
    without contention. Returns None when no claimable job exists.

    The caller must commit the transaction after receiving a ClaimedJob.
    """
    now = datetime.now(tz=UTC)

    # Select the oldest PENDING job, skip any row locked by another worker.
    stmt = (
        select(EnrichmentJob)
        .where(EnrichmentJob.status == EnrichmentStatus.PENDING)
        .order_by(EnrichmentJob.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = await session.scalar(stmt)
    if job is None:
        return None

    # Transition PENDING → ENRICHING.
    job.status = EnrichmentStatus.ENRICHING
    job.started_at = now
    await session.execute(
        update(Company)
        .where(
            Company.id == job.company_id,
            Company.active_assessment_id.is_(None),
        )
        .values(enrichment_status=EnrichmentStatus.ENRICHING)
    )
    await session.flush()

    logger.info(
        "job_claimed",
        extra={
            "job_id": str(job.id),
            "company_id": str(job.company_id),
            "job_type": job.job_type.value,
        },
    )
    return ClaimedJob(
        job_id=job.id,
        company_id=job.company_id,
        job_type=job.job_type,
        prompt_snapshot=job.prompt_snapshot,
        prompt_version=job.prompt_version,
        parent_job_id=job.parent_job_id,
        selected_retry_sources=list(job.selected_retry_sources),
        baseline_assessment_id=job.baseline_assessment_id,
        created_by_user_id=job.created_by_user_id,
    )


async def finish_job_done(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    company_id: uuid.UUID,
    active_assessment_id: uuid.UUID,
) -> None:
    """Mark an ENRICHING job as DONE and update the company's enrichment status.

    Also sets company.enriched_at and company.active_assessment_id atomically.
    Caller must commit.
    """
    now = datetime.now(tz=UTC)

    await session.execute(
        update(EnrichmentJob)
        .where(
            EnrichmentJob.id == job_id,
            EnrichmentJob.status == EnrichmentStatus.ENRICHING,
        )
        .values(status=EnrichmentStatus.DONE, finished_at=now)
    )
    await session.execute(
        update(Company)
        .where(Company.id == company_id)
        .values(
            enrichment_status=EnrichmentStatus.DONE,
            enriched_at=now,
            active_assessment_id=active_assessment_id,
        )
    )
    logger.info(
        "job_done",
        extra={
            "job_id": str(job_id),
            "company_id": str(company_id),
            "active_assessment_id": str(active_assessment_id),
        },
    )


async def finish_job_failed(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    company_id: uuid.UUID,
    failure_code: str,
    failure_detail: str,
) -> None:
    """Mark an ENRICHING job as FAILED and update the company's enrichment status.

    Company.active_assessment_id is NOT changed; any prior valid assessment stays active.
    Caller must commit.
    """
    now = datetime.now(tz=UTC)

    await session.execute(
        update(EnrichmentJob)
        .where(
            EnrichmentJob.id == job_id,
            EnrichmentJob.status == EnrichmentStatus.ENRICHING,
        )
        .values(
            status=EnrichmentStatus.FAILED,
            finished_at=now,
            failure_code=failure_code,
            failure_detail=failure_detail,
        )
    )
    await session.execute(
        update(Company)
        .where(
            Company.id == company_id,
            # Only move to FAILED when currently ENRICHING; DONE must not be downgraded.
            Company.enrichment_status == EnrichmentStatus.ENRICHING,
        )
        .values(enrichment_status=EnrichmentStatus.FAILED)
    )
    logger.warning(
        "job_failed",
        extra={
            "job_id": str(job_id),
            "company_id": str(company_id),
            "failure_code": failure_code,
        },
    )


async def finish_source_retry_no_change(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
) -> None:
    """Finish a source-retry child without replacing the current company projection."""
    now = datetime.now(tz=UTC)
    await session.execute(
        update(EnrichmentJob)
        .where(
            EnrichmentJob.id == job_id,
            EnrichmentJob.job_type == JobType.SOURCE_RETRY,
            EnrichmentJob.status == EnrichmentStatus.ENRICHING,
        )
        .values(
            status=EnrichmentStatus.DONE,
            retry_outcome=RetryOutcome.NO_CHANGE,
            finished_at=now,
        )
    )
    logger.info("source_retry_no_change", extra={"job_id": str(job_id)})


async def resolve_manual_ai_done(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    company_id: uuid.UUID,
    active_assessment_id: uuid.UUID,
) -> bool:
    """Apply the sole FAILED → DONE resolution after a valid manual AI-only attempt.

    This is the ONLY permitted transition from FAILED to DONE. It applies only
    when the job is FAILED (i.e., source work was successful but AI previously
    failed). No source work or ENRICHING transition occurs.

    Returns True if the transition was applied, False if the job was not FAILED
    (e.g., already DONE, still ENRICHING, or PENDING).

    Caller must commit.
    """
    now = datetime.now(tz=UTC)

    result = await session.execute(
        update(EnrichmentJob)
        .where(
            EnrichmentJob.id == job_id,
            EnrichmentJob.status == EnrichmentStatus.FAILED,
        )
        .values(status=EnrichmentStatus.DONE, finished_at=now)
        .returning(EnrichmentJob.id)
    )
    applied = result.scalar_one_or_none() is not None

    if applied:
        await session.execute(
            update(Company)
            .where(Company.id == company_id)
            .values(
                enrichment_status=EnrichmentStatus.DONE,
                enriched_at=now,
                active_assessment_id=active_assessment_id,
            )
        )
        logger.info(
            "job_manual_ai_done",
            extra={
                "job_id": str(job_id),
                "company_id": str(company_id),
                "active_assessment_id": str(active_assessment_id),
            },
        )
    else:
        logger.warning(
            "job_manual_ai_done_skipped",
            extra={"job_id": str(job_id), "reason": "job not in FAILED state"},
        )
    return applied
