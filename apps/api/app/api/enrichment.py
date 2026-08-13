"""Enrichment endpoints for triggering and retrieving job status.

Provides:
  - POST /companies/{companyId}/enrichment (startEnrichment)
  - GET /enrichment-jobs/{jobId} (getEnrichmentJob)
  - POST /enrichment-jobs/{jobId}/source-retries (retry changed/failed sources)
  - POST /enrichment-jobs/{jobId}/ai-retries (retryAi)

See: specs/001-company-enrichment-mvp/contracts/openapi.yaml
"""

import uuid

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.errors import AppProblem, documented_errors
from app.companies.schemas import (
    AnalysisAttemptResponse,
    EnrichmentJobResponse,
    SourceAttemptResponse,
)
from app.companies.source_targets import resolve_source_targets
from app.enrichment.analysis import ManualAiRetryError, queue_manual_ai_retry
from app.enrichment.jobs import create_ai_retry_job, create_initial_job, create_source_retry_job
from app.models.enums import EnrichmentStatus, SourceStatus, SourceType
from app.models.tables import (
    AnalysisAttempt,
    Company,
    EnrichmentJob,
    JobSourceInput,
    SourceAttempt,
)

router = APIRouter(tags=["Enrichment"])


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class SourceRetryRequest(BaseModel):
    sources: list[SourceType] = Field(..., min_length=1)
    reason: str | None = Field(None, max_length=1000)


class AiRetryRequest(BaseModel):
    reason: str | None = Field(None, max_length=1000)


# ---------------------------------------------------------------------------
# Projection Helper
# ---------------------------------------------------------------------------


async def project_enrichment_job(
    session: DatabaseSession,
    job: EnrichmentJob,
    company: Company,
) -> EnrichmentJobResponse:
    """Project EnrichmentJob to EnrichmentJobResponse including attempts lists."""
    # 1. Fetch source attempts linked via JobSourceInput
    source_stmt = (
        select(SourceAttempt, JobSourceInput.usage)
        .join(JobSourceInput, JobSourceInput.source_attempt_id == SourceAttempt.id)
        .where(JobSourceInput.job_id == job.id)
        .order_by(
            SourceAttempt.created_at.asc()
            if hasattr(SourceAttempt, "created_at")
            else SourceAttempt.attempt_number.asc()
        )
    )
    source_results = await session.execute(source_stmt)

    sources_list = []
    for attempt, usage in source_results:
        sources_list.append(
            SourceAttemptResponse(
                id=attempt.id,
                source=attempt.source_type.value,
                address_or_identifier=attempt.request_target,
                status=attempt.status.value,
                attempt_number=attempt.attempt_number,
                usage=usage.value,
                owning_job_id=attempt.owning_job_id,
                failure_code=attempt.failure_code,
                failure_reason=attempt.failure_detail,
                observed_at=attempt.finished_at,
            )
        )

    # 2. Fetch analysis attempts
    analysis_stmt = (
        select(AnalysisAttempt)
        .where(AnalysisAttempt.job_id == job.id)
        .order_by(AnalysisAttempt.attempt_number.asc())
    )
    analysis_results = await session.scalars(analysis_stmt)

    analysis_attempts_list = []
    for attempt in analysis_results:
        analysis_attempts_list.append(
            {
                "id": str(attempt.id),
                "jobId": str(attempt.job_id),
                "trigger": attempt.trigger.value,
                "status": attempt.status.value,
                "attemptNumber": attempt.attempt_number,
                "promptVersion": attempt.prompt_version,
                "failureCode": attempt.failure_code,
                "failureReason": attempt.failure_detail,
                "assessmentId": str(attempt.assessment_id) if attempt.assessment_id else None,
                "createdAt": attempt.created_at.isoformat() if attempt.created_at else None,
                "finishedAt": attempt.finished_at.isoformat() if attempt.finished_at else None,
            }
        )

    return EnrichmentJobResponse(
        id=job.id,
        company_id=job.company_id,
        job_type=job.job_type.value,
        parent_job_id=job.parent_job_id,
        status=job.status,
        selected_retry_sources=list(job.selected_retry_sources),
        retry_reason=job.retry_reason,
        result_code=job.retry_outcome.value if job.retry_outcome else None,
        failure_code=job.failure_code,
        failure_reason=job.failure_detail,
        baseline_assessment_id=job.baseline_assessment_id,
        active_assessment_id=company.active_assessment_id,
        sources=sources_list,
        analysis_attempts=analysis_attempts_list,
        prompt_version=job.prompt_version,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def project_analysis_attempt(attempt: AnalysisAttempt) -> AnalysisAttemptResponse:
    return AnalysisAttemptResponse(
        id=attempt.id,
        job_id=attempt.job_id,
        trigger=attempt.trigger.value,
        status=attempt.status.value,
        attempt_number=attempt.attempt_number,
        prompt_version=attempt.prompt_version,
        failure_code=attempt.failure_code,
        failure_reason=attempt.failure_detail,
        assessment_id=attempt.assessment_id,
        created_at=attempt.created_at,
        finished_at=attempt.finished_at,
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post(
    "/companies/{company_id}/enrichment",
    response_model=EnrichmentJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=documented_errors(401, 404, 409, 500, 503),
)
async def start_enrichment(
    company_id: uuid.UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> EnrichmentJobResponse:
    """Queue an initial enrichment job for a company."""
    company = await session.get(Company, company_id)
    if company is None:
        raise AppProblem(404, "COMPANY_NOT_FOUND", "Not Found", "Company not found.")

    # Check for active job.
    stmt = select(EnrichmentJob).where(
        EnrichmentJob.company_id == company_id,
        EnrichmentJob.status.in_([EnrichmentStatus.PENDING, EnrichmentStatus.ENRICHING]),
    )
    active_job = await session.scalar(stmt)
    if active_job is not None:
        raise AppProblem(
            409,
            "ENRICHMENT_ACTIVE",
            "Conflict",
            "Enrichment is already pending or running for this company.",
        )

    prior_source_attempt = await session.scalar(
        select(SourceAttempt.id)
        .where(SourceAttempt.company_id == company_id)
        .limit(1)
    )
    if prior_source_attempt is not None:
        raise AppProblem(
            409,
            "USE_SOURCE_RETRY",
            "Conflict",
            "Retry only changed or failed sources through the source-retry operation.",
        )

    # Set company status to PENDING and queue the initial job.
    company.enrichment_status = EnrichmentStatus.PENDING
    job = await create_initial_job(session, company=company, created_by_user_id=current_user.id)
    await session.commit()

    return await project_enrichment_job(session, job, company)


@router.post(
    "/companies/{company_id}/ai-retries",
    response_model=EnrichmentJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=documented_errors(401, 404, 409, 422, 500, 503),
)
async def retry_company_ai(
    company_id: uuid.UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
    payload: AiRetryRequest | None = None,
) -> EnrichmentJobResponse:
    """Queue AI-only analysis from the company's latest stored data."""
    company = await session.get(Company, company_id)
    if company is None:
        raise AppProblem(404, "COMPANY_NOT_FOUND", "Not Found", "Company not found.")

    active_job = await session.scalar(
        select(EnrichmentJob).where(
            EnrichmentJob.company_id == company_id,
            EnrichmentJob.status.in_([EnrichmentStatus.PENDING, EnrichmentStatus.ENRICHING]),
        )
    )
    if active_job is not None:
        raise AppProblem(
            409,
            "ENRICHMENT_ACTIVE",
            "Conflict",
            "Enrichment or AI analysis is already pending or running for this company.",
        )

    parent_job = await session.scalar(
        select(EnrichmentJob)
        .where(EnrichmentJob.company_id == company_id)
        .order_by(EnrichmentJob.created_at.desc(), EnrichmentJob.id.desc())
        .limit(1)
    )
    has_collected_data = await session.scalar(
        select(SourceAttempt.id)
        .where(
            SourceAttempt.company_id == company_id,
            SourceAttempt.status == SourceStatus.COMPLETED,
        )
        .limit(1)
    )
    if parent_job is None or has_collected_data is None:
        raise AppProblem(
            409,
            "AI_RETRY_NOT_ELIGIBLE",
            "Conflict",
            "The company must have completed enrichment data before AI can be retried.",
        )

    job = await create_ai_retry_job(
        session,
        company=company,
        parent_job=parent_job,
        created_by_user_id=current_user.id,
    )
    if payload and payload.reason:
        job.retry_reason = payload.reason
    await session.commit()
    return await project_enrichment_job(session, job, company)


@router.get(
    "/enrichment-jobs/{job_id}",
    response_model=EnrichmentJobResponse,
    responses=documented_errors(401, 404, 500, 503),
)
async def get_enrichment_job(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> EnrichmentJobResponse:
    """Get the detail of a claimed or completed enrichment job."""
    job = await session.get(EnrichmentJob, job_id)
    if job is None:
        raise AppProblem(404, "JOB_NOT_FOUND", "Not Found", "Job not found.")

    company = await session.get(Company, job.company_id)
    return await project_enrichment_job(session, job, company)


@router.post(
    "/enrichment-jobs/{job_id}/source-retries",
    response_model=EnrichmentJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=documented_errors(401, 404, 409, 422, 500, 503),
)
async def retry_failed_sources(
    job_id: uuid.UUID,
    payload: SourceRetryRequest,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> EnrichmentJobResponse:
    """Queue a child job for sources whose target changed or latest attempt failed."""
    parent_job = await session.get(EnrichmentJob, job_id)
    if parent_job is None:
        raise AppProblem(404, "JOB_NOT_FOUND", "Not Found", "Job not found.")
    if parent_job.status not in {EnrichmentStatus.DONE, EnrichmentStatus.FAILED}:
        raise AppProblem(
            409,
            "PARENT_JOB_NOT_TERMINAL",
            "Conflict",
            "Source retry requires a completed or failed parent job.",
        )

    company = await session.get(Company, parent_job.company_id)
    if company is None:
        raise AppProblem(404, "COMPANY_NOT_FOUND", "Not Found", "Company not found.")

    active_job = await session.scalar(
        select(EnrichmentJob.id)
        .where(
            EnrichmentJob.company_id == company.id,
            EnrichmentJob.status.in_([EnrichmentStatus.PENDING, EnrichmentStatus.ENRICHING]),
        )
        .limit(1)
    )
    if active_job is not None:
        raise AppProblem(
            409,
            "ENRICHMENT_ACTIVE",
            "Conflict",
            "Enrichment or AI analysis is already pending or running for this company.",
        )

    selected_sources = list(dict.fromkeys(payload.sources))
    if len(selected_sources) != len(payload.sources):
        raise AppProblem(
            422,
            "DUPLICATE_RETRY_SOURCE",
            "Validation Error",
            "A source may be selected only once.",
        )

    attempts = list(
        (
            await session.scalars(
                select(SourceAttempt)
                .where(SourceAttempt.company_id == company.id)
                .order_by(
                    SourceAttempt.started_at.desc().nullslast(),
                    SourceAttempt.finished_at.desc().nullslast(),
                    SourceAttempt.id.desc(),
                )
            )
        ).all()
    )
    latest_by_source: dict[SourceType, SourceAttempt] = {}
    for attempt in attempts:
        latest_by_source.setdefault(attempt.source_type, attempt)

    targets = resolve_source_targets(company)
    ineligible: list[str] = []
    for source_type in selected_sources:
        current_target = targets[source_type.value.lower()]
        latest = latest_by_source.get(source_type)
        target_changed = latest is None or not _same_source_target(
            latest.request_target, current_target
        )
        latest_failed = latest is not None and latest.status == SourceStatus.FAILED
        if current_target is None or not (target_changed or latest_failed):
            ineligible.append(source_type.value)

    if ineligible:
        raise AppProblem(
            409,
            "SOURCE_RETRY_NOT_ELIGIBLE",
            "Conflict",
            "Only sources with a changed target or a latest FAILED attempt can be retried: "
            + ", ".join(ineligible),
        )

    job = await create_source_retry_job(
        session,
        company=company,
        parent_job=parent_job,
        selected_sources=[source.value for source in selected_sources],
        created_by_user_id=current_user.id,
        retry_reason=payload.reason,
    )
    await session.commit()
    return await project_enrichment_job(session, job, company)


def _same_source_target(left: str | None, right: str | None) -> bool:
    def normalize(value: str | None) -> str | None:
        return value.strip().rstrip("/").casefold() if value and value.strip() else None

    return normalize(left) == normalize(right)


@router.post(
    "/enrichment-jobs/{job_id}/ai-retries",
    response_model=AnalysisAttemptResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=documented_errors(401, 404, 409, 422, 500, 503),
)
async def retry_ai(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
    payload: AiRetryRequest | None = None,
) -> AnalysisAttemptResponse:
    """Queue AI analysis using saved snapshots and the job's prompt snapshot."""
    _ = payload
    try:
        attempt = await queue_manual_ai_retry(
            session,
            job_id=job_id,
            created_by_user_id=current_user.id,
        )
        await session.commit()
    except ManualAiRetryError as exc:
        await session.rollback()
        reason = str(exc)
        if reason == "JOB_NOT_FOUND":
            raise AppProblem(404, "JOB_NOT_FOUND", "Not Found", "Job not found.") from None
        details = {
            "JOB_NOT_FAILED": "The job is not in FAILED state.",
            "NO_COMPLETED_SOURCE": "The job has no completed source snapshots.",
            "NO_TERMINAL_AI_FAILURE": "The job has no terminal AI failure to retry.",
            "AI_RETRY_ACTIVE": "An AI-only retry is already pending or running.",
        }
        raise AppProblem(
            409,
            reason,
            "Conflict",
            details.get(reason, "The job is not eligible for AI-only retry."),
        ) from None
    return project_analysis_attempt(attempt)
