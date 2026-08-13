import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.companies.identity import (
    find_duplicate,
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website_domain,
)
from app.companies.schemas import CompanyCreate, CompanyUpdate
from app.enrichment.jobs import create_initial_job
from app.models.enums import DataOrigin, EnrichmentStatus
from app.models.tables import Company, EnrichmentJob, FieldProvenance

_UPDATE_FIELD_MAP = {
    "name": "name",
    "website": "website",
    "linkedin": "linkedin",
    "facebook": "facebook",
    "twitter": "twitter",
    "company_phone": "companyPhone",
    "street": "street",
    "city": "city",
    "state": "state",
    "country": "country",
    "postcode": "postcode",
    "industry": "industry",
    "employee_count": "employeeCount",
    "founded_year": "foundedYear",
    "sic_codes": "sicCodes",
    "naics_codes": "naicsCodes",
    "keywords": "keywords",
    "technologies": "technologies",
    "parent_company_name": "parentCompanyName",
    "retail_locations": "retailLocations",
    "annual_revenue_usd": "annualRevenueUsd",
    "total_funding": "totalFunding",
    "latest_funding_round": "latestFundingRound",
    "latest_funding_amount": "latestFundingAmount",
    "last_raised_at": "lastRaisedAt",
}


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


async def update_company(
    session: AsyncSession,
    *,
    company: Company,
    payload: CompanyUpdate,
) -> Company:
    """Apply a validated partial manual edit and preserve field-level audit history."""
    changes = payload.model_dump(exclude_unset=True)
    source_target_changes = changes.pop("source_targets", None) or {}
    for identity_target in ("website", "linkedin"):
        if identity_target in source_target_changes:
            changes[identity_target] = source_target_changes.pop(identity_target)
    for url_field in ("website", "linkedin", "facebook", "twitter"):
        if url_field in changes and changes[url_field] is not None:
            changes[url_field] = str(changes[url_field])
    if "name" in changes:
        changes["name"] = changes["name"].strip()
    website_value = changes.get("website")
    linkedin_value = changes.get("linkedin")
    website = str(website_value) if website_value is not None else None
    linkedin = str(linkedin_value) if linkedin_value is not None else None
    next_name = changes.get("name", company.name)
    next_website = website if "website" in changes else company.website
    next_linkedin = linkedin if "linkedin" in changes else company.linkedin

    normalized_name = normalize_company_name(next_name)
    normalized_website = normalize_website_domain(next_website)
    normalized_linkedin = normalize_linkedin_url(next_linkedin)
    duplicate = await find_duplicate(
        session,
        normalized_website_domain=normalized_website,
        normalized_linkedin_url=normalized_linkedin,
        normalized_name=normalized_name,
        exclude_company_id=company.id,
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

    if "website" in changes:
        changes["website"] = website
    if "linkedin" in changes:
        changes["linkedin"] = linkedin
    for field_name, value in changes.items():
        setattr(company, field_name, value)
    company.normalized_name = normalized_name
    company.normalized_website_domain = normalized_website
    company.normalized_linkedin_url = normalized_linkedin
    company.manually_edited = True

    if source_target_changes:
        next_source_targets = dict(company.source_targets or {})
        for target_name, target_value in source_target_changes.items():
            next_source_targets[target_name] = (
                str(target_value) if target_value is not None else None
            )
        company.source_targets = next_source_targets

    observed_at = datetime.now(tz=UTC)
    for field_name in changes:
        session.add(
            FieldProvenance(
                company_id=company.id,
                field_name=_UPDATE_FIELD_MAP[field_name],
                origin=DataOrigin.MANUAL,
                observed_at=observed_at,
            )
        )
    for target_name in source_target_changes:
        session.add(
            FieldProvenance(
                company_id=company.id,
                field_name=f"sourceTargets.{target_name}",
                origin=DataOrigin.MANUAL,
                observed_at=observed_at,
            )
        )
    await session.flush()
    return company
