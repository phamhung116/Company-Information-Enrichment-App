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
