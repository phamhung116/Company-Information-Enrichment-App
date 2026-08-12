import uuid

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.models.enums import EnrichmentStatus
from app.models.tables import (
    AnalysisAttempt,
    Company,
    Contact,
    EnrichmentJob,
    FieldProvenance,
    JobSourceInput,
    OpportunityAssessment,
    ProviderThrottleLease,
    Signal,
    SourceAttempt,
)


async def delete_companies(
    session: AsyncSession, *, company_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    """Delete selected companies and their private enrichment history atomically."""
    companies = list(
        (
            await session.scalars(
                select(Company)
                .where(Company.id.in_(company_ids))
                .order_by(Company.id)
                .with_for_update()
            )
        ).all()
    )
    found_ids = {company.id for company in companies}
    missing_ids = [company_id for company_id in company_ids if company_id not in found_ids]
    if missing_ids:
        raise AppProblem(
            404,
            "COMPANY_NOT_FOUND",
            "Not Found",
            "One or more selected companies no longer exist.",
            {"missingCompanyIds": [str(company_id) for company_id in missing_ids]},
        )

    jobs = list(
        (
            await session.scalars(
                select(EnrichmentJob)
                .where(EnrichmentJob.company_id.in_(company_ids))
                .order_by(EnrichmentJob.id)
                .with_for_update()
            )
        ).all()
    )
    active_ids = list(
        dict.fromkeys(
            job.company_id
            for job in jobs
            if job.status in (EnrichmentStatus.PENDING, EnrichmentStatus.ENRICHING)
        )
    )
    if active_ids:
        raise AppProblem(
            409,
            "COMPANY_ENRICHMENT_ACTIVE",
            "Conflict",
            "A selected company has enrichment pending or in progress.",
            {"activeCompanyIds": [str(company_id) for company_id in active_ids]},
        )

    job_ids = [job.id for job in jobs]
    source_attempt_ids = list(
        (
            await session.scalars(
                select(SourceAttempt.id).where(SourceAttempt.company_id.in_(company_ids))
            )
        ).all()
    )
    analysis_attempt_ids = (
        list(
            (
                await session.scalars(
                    select(AnalysisAttempt.id).where(AnalysisAttempt.job_id.in_(job_ids))
                )
            ).all()
        )
        if job_ids
        else []
    )

    await session.execute(
        update(Company).where(Company.id.in_(company_ids)).values(active_assessment_id=None)
    )
    if job_ids:
        await session.execute(
            update(EnrichmentJob)
            .where(EnrichmentJob.id.in_(job_ids))
            .values(baseline_assessment_id=None)
        )
    if analysis_attempt_ids:
        await session.execute(
            update(AnalysisAttempt)
            .where(AnalysisAttempt.id.in_(analysis_attempt_ids))
            .values(assessment_id=None)
        )

    await session.execute(
        delete(FieldProvenance).where(FieldProvenance.company_id.in_(company_ids))
    )
    await session.execute(delete(Contact).where(Contact.company_id.in_(company_ids)))
    await session.execute(delete(Signal).where(Signal.company_id.in_(company_ids)))
    if source_attempt_ids:
        await session.execute(
            delete(ProviderThrottleLease).where(
                ProviderThrottleLease.source_attempt_id.in_(source_attempt_ids)
            )
        )
        await session.execute(
            delete(JobSourceInput).where(
                JobSourceInput.source_attempt_id.in_(source_attempt_ids)
            )
        )
    await session.execute(
        delete(OpportunityAssessment).where(
            OpportunityAssessment.company_id.in_(company_ids)
        )
    )
    if analysis_attempt_ids:
        await session.execute(
            delete(AnalysisAttempt).where(AnalysisAttempt.id.in_(analysis_attempt_ids))
        )
    if source_attempt_ids:
        await session.execute(
            delete(SourceAttempt).where(SourceAttempt.id.in_(source_attempt_ids))
        )
    if job_ids:
        await session.execute(
            delete(JobSourceInput).where(JobSourceInput.job_id.in_(job_ids))
        )
        await session.execute(
            delete(EnrichmentJob).where(
                EnrichmentJob.id.in_(job_ids), EnrichmentJob.parent_job_id.is_not(None)
            )
        )
        await session.execute(
            delete(EnrichmentJob).where(EnrichmentJob.id.in_(job_ids))
        )

    await session.execute(delete(Company).where(Company.id.in_(company_ids)))
    return company_ids
