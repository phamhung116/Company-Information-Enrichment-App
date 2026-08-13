import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import EnrichmentStatus, JobType
from app.models.tables import Company, EnrichmentJob
from app.prompts.repository import get_or_create_active_prompt


async def create_initial_job(
    session: AsyncSession, *, company: Company, created_by_user_id: uuid.UUID
) -> EnrichmentJob:
    prompt = await get_or_create_active_prompt(session)
    job = EnrichmentJob(
        company_id=company.id,
        job_type=JobType.INITIAL,
        status=EnrichmentStatus.PENDING,
        selected_retry_sources=[],
        prompt_configuration_id=prompt.id,
        prompt_version=prompt.version,
        prompt_snapshot=prompt.content,
        created_by_user_id=created_by_user_id,
    )
    session.add(job)
    await session.flush()
    return job


async def create_ai_retry_job(
    session: AsyncSession,
    *,
    company: Company,
    parent_job: EnrichmentJob,
    created_by_user_id: uuid.UUID,
) -> EnrichmentJob:
    """Queue AI-only reanalysis with the current active prompt and no source work."""
    prompt = await get_or_create_active_prompt(session)
    job = EnrichmentJob(
        company_id=company.id,
        job_type=JobType.AI_RETRY,
        parent_job_id=parent_job.id,
        status=EnrichmentStatus.PENDING,
        selected_retry_sources=[],
        baseline_assessment_id=company.active_assessment_id,
        prompt_configuration_id=prompt.id,
        prompt_version=prompt.version,
        prompt_snapshot=prompt.content,
        created_by_user_id=created_by_user_id,
    )
    session.add(job)
    await session.flush()
    return job


async def create_source_retry_job(
    session: AsyncSession,
    *,
    company: Company,
    parent_job: EnrichmentJob,
    selected_sources: list[str],
    created_by_user_id: uuid.UUID,
    retry_reason: str | None = None,
) -> EnrichmentJob:
    """Queue a child job that fetches only the explicitly selected sources."""
    prompt = await get_or_create_active_prompt(session)
    job = EnrichmentJob(
        company_id=company.id,
        job_type=JobType.SOURCE_RETRY,
        parent_job_id=parent_job.id,
        status=EnrichmentStatus.PENDING,
        selected_retry_sources=selected_sources,
        retry_reason=retry_reason,
        baseline_assessment_id=company.active_assessment_id,
        prompt_configuration_id=prompt.id,
        prompt_version=prompt.version,
        prompt_snapshot=prompt.content,
        created_by_user_id=created_by_user_id,
    )
    session.add(job)
    await session.flush()
    return job
