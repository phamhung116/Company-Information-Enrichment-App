import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import CurrentUser, DatabaseSession
from app.api.errors import AppProblem, documented_errors
from app.companies.identity import (
    find_duplicate,
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website_domain,
)
from app.companies.projections import company_summary, enrichment_job
from app.companies.queries import get_company_detail, get_contact, list_companies
from app.companies.schemas import (
    CompanyCreate,
    CompanyCreated,
    CompanyDetail,
    CompanyPage,
    ContactResponse,
    EnrichmentJobResponse,
)
from app.companies.service import create_company, start_company_enrichment
from app.models.enums import EnrichmentStatus

router = APIRouter(prefix="/companies", tags=["Companies"])


@router.get("", response_model=CompanyPage, responses=documented_errors(401, 422, 500, 503))
async def companies(
    current_user: CurrentUser,
    session: DatabaseSession,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 25,
    search: Annotated[str | None, Query(max_length=200)] = None,
    enrichment_status: Annotated[EnrichmentStatus | None, Query(alias="enrichmentStatus")] = None,
) -> CompanyPage:
    return await list_companies(
        session,
        page=page,
        page_size=page_size,
        search=search,
        enrichment_status=enrichment_status,
    )


@router.post(
    "",
    response_model=CompanyCreated,
    status_code=status.HTTP_201_CREATED,
    responses=documented_errors(401, 409, 422, 500, 503),
)
async def add_company(
    payload: CompanyCreate, current_user: CurrentUser, session: DatabaseSession
) -> CompanyCreated:
    try:
        company, job = await create_company(
            session, payload=payload, created_by_user_id=current_user.id
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        duplicate = await find_duplicate(
            session,
            normalized_website_domain=normalize_website_domain(
                str(payload.website) if payload.website else None
            ),
            normalized_linkedin_url=normalize_linkedin_url(
                str(payload.linkedin) if payload.linkedin else None
            ),
            normalized_name=normalize_company_name(payload.name),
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
            ) from None
        raise
    return CompanyCreated(
        company=company_summary(company), enrichment_job=enrichment_job(job, company)
    )


@router.get(
    "/{company_id}",
    response_model=CompanyDetail,
    responses=documented_errors(401, 404, 422, 500, 503),
)
async def company_detail(
    company_id: uuid.UUID, current_user: CurrentUser, session: DatabaseSession
) -> CompanyDetail:
    return await get_company_detail(session, company_id)


@router.post(
    "/{company_id}/enrichment",
    response_model=EnrichmentJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    responses=documented_errors(401, 404, 409, 422, 500, 503),
)
async def start_enrichment(
    company_id: uuid.UUID, current_user: CurrentUser, session: DatabaseSession
) -> EnrichmentJobResponse:
    company, job = await start_company_enrichment(
        session, company_id=company_id, created_by_user_id=current_user.id
    )
    await session.commit()
    return enrichment_job(job, company)


@router.get(
    "/{company_id}/contacts/{contact_id}",
    response_model=ContactResponse,
    responses=documented_errors(401, 404, 422, 500, 503),
)
async def contact_detail(
    company_id: uuid.UUID,
    contact_id: uuid.UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> ContactResponse:
    return await get_contact(session, company_id=company_id, contact_id=contact_id)
