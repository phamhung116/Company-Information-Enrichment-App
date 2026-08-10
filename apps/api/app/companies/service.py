import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.companies.identity import (
    find_duplicate,
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website_domain,
)
from app.companies.schemas import CompanyCreate
from app.enrichment.jobs import create_initial_job
from app.models.enums import EnrichmentStatus, JobType
from app.models.tables import Company, EnrichmentJob


async def create_company(
    session: AsyncSession, *, payload: CompanyCreate, created_by_user_id: uuid.UUID
) -> tuple[Company, EnrichmentJob]:
    website = str(payload.website) if payload.website else None
    linkedin = str(payload.linkedin) if payload.linkedin else None
    normalized_name = normalize_company_name(payload.name)
    normalized_website = normalize_website_domain(website)
    normalized_linkedin = normalize_linkedin_url(linkedin)

    duplicate = await find_duplicate(
        session,
        normalized_website_domain=normalized_website,
        normalized_linkedin_url=normalized_linkedin,
        normalized_name=normalized_name,
    )
    if duplicate:
        raise AppProblem(
            409,
            "DUPLICATE_COMPANY",
            "Conflict",
            "A matching company already exists.",
            {
                "existingCompanyId": str(duplicate.company_id),
                "duplicateMatchedBy": duplicate.matched_by,
            },
        )

    company = Company(
        name=payload.name,
        website=website,
        linkedin=linkedin,
        normalized_name=normalized_name,
        normalized_website_domain=normalized_website,
        normalized_linkedin_url=normalized_linkedin,
        enrichment_status=EnrichmentStatus.PENDING,
        additional_fields={},
    )
    session.add(company)
    await session.flush()
    job = await create_initial_job(session, company=company, created_by_user_id=created_by_user_id)
    return company, job


async def start_company_enrichment(
    session: AsyncSession, *, company_id: uuid.UUID, created_by_user_id: uuid.UUID
) -> tuple[Company, EnrichmentJob]:
    company = await session.scalar(
        select(Company).where(Company.id == company_id).with_for_update()
    )
    if company is None:
        raise AppProblem(404, "COMPANY_NOT_FOUND", "Not found", "Company not found.")
    if company.enrichment_status != EnrichmentStatus.PENDING:
        raise AppProblem(
            409,
            "ENRICHMENT_INVALID_STATE",
            "Conflict",
            "Enrichment can only be started for a pending company.",
        )

    existing_job = await session.scalar(
        select(EnrichmentJob).where(
            EnrichmentJob.company_id == company.id,
            EnrichmentJob.job_type == JobType.INITIAL,
        )
    )
    if existing_job is not None:
        raise AppProblem(
            409,
            "ENRICHMENT_ALREADY_STARTED",
            "Conflict",
            "Initial enrichment has already been started for this company.",
        )

    job = await create_initial_job(
        session, company=company, created_by_user_id=created_by_user_id
    )
    company.enrichment_status = EnrichmentStatus.ENRICHING
    await session.flush()
    return company, job
