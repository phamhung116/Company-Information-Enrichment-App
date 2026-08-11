import uuid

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
from app.models.enums import EnrichmentStatus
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
