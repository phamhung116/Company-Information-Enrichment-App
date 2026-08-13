import math
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppProblem
from app.companies.projections import company_summary
from app.companies.schemas import (
    CompanyDetail,
    CompanyPage,
    ContactResponse,
    SignalResponse,
    SourceAttemptResponse,
)
from app.enrichment.normalize import field_status_snapshot
from app.models.enums import EnrichmentStatus, SourceType, SourceUsage
from app.models.tables import (
    Company,
    Contact,
    FieldProvenance,
    JobSourceInput,
    OpportunityAssessment,
    Signal,
    SourceAttempt,
)


async def list_companies(
    session: AsyncSession,
    *,
    page: int,
    page_size: int,
    search: str | None,
    enrichment_status: EnrichmentStatus | None,
) -> CompanyPage:
    filters = []
    if search and search.strip():
        term = f"%{search.strip()}%"
        filters.append(or_(Company.name.ilike(term), Company.website.ilike(term)))
    if enrichment_status:
        filters.append(Company.enrichment_status == enrichment_status)

    total = await session.scalar(select(func.count(Company.id)).where(*filters)) or 0
    statement = (
        select(Company, OpportunityAssessment)
        .outerjoin(OpportunityAssessment, Company.active_assessment_id == OpportunityAssessment.id)
        .where(*filters)
        .order_by(Company.created_at.desc(), Company.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows = (await session.execute(statement)).all()
    return CompanyPage(
        page=page,
        page_size=page_size,
        total_items=total,
        total_pages=math.ceil(total / page_size) if total else 0,
        items=[company_summary(company, assessment) for company, assessment in rows],
    )


async def get_company_detail(session: AsyncSession, company_id: uuid.UUID) -> CompanyDetail:
    row = (
        await session.execute(
            select(Company, OpportunityAssessment)
            .outerjoin(
                OpportunityAssessment, Company.active_assessment_id == OpportunityAssessment.id
            )
            .where(Company.id == company_id)
        )
    ).one_or_none()
    if row is None:
        raise AppProblem(404, "COMPANY_NOT_FOUND", "Not found", "Company not found.")
    company, assessment = row

    source_rows = (
        await session.execute(
            select(SourceAttempt, JobSourceInput.usage)
            .outerjoin(JobSourceInput, JobSourceInput.source_attempt_id == SourceAttempt.id)
            .where(SourceAttempt.company_id == company.id)
            .order_by(SourceAttempt.started_at.nullsfirst(), SourceAttempt.id)
        )
    ).all()
    contacts = (
        await session.scalars(
            select(Contact).where(Contact.company_id == company.id).order_by(Contact.created_at)
        )
    ).all()
    contact_source_types = {attempt.id: attempt.source_type for attempt, _usage in source_rows}
    signals = (
        await session.scalars(
            select(Signal).where(Signal.company_id == company.id).order_by(Signal.created_at)
        )
    ).all()

    summary = company_summary(company, assessment)
    imported_source_urls = (
        await session.scalars(
            select(FieldProvenance.source_url).where(
                FieldProvenance.company_id == company.id,
                FieldProvenance.field_name == "sourceUrls",
                FieldProvenance.source_url.is_not(None),
            )
        )
    ).all()
    source_urls = list(
        dict.fromkeys(
            url for url in (company.website, company.linkedin, *imported_source_urls) if url
        )
    )
    assessment_payload = None
    if assessment:
        assessment_payload = {
            "id": assessment.id,
            "assessmentVersion": assessment.assessment_version,
            "analysisAttemptId": assessment.analysis_attempt_id,
            "fitScore": assessment.fit_score,
            "opportunityTypes": assessment.opportunity_types,
            "budgetSignal": assessment.budget_signal.value,
            "companyStage": assessment.company_stage,
            "techStack": assessment.tech_stack or [],
            "bantTimeline": assessment.bant_timeline,
            "budgetEvidence": assessment.budget_evidence,
            "fitNote": assessment.fit_note,
            "callBrief": assessment.call_brief,
            "background": {
                "summary": assessment.bg_summary,
                "overview": assessment.bg_overview,
                "businessModel": assessment.bg_business_model,
                "marketGrowth": assessment.bg_market_growth,
                "techTeam": assessment.bg_tech_team,
                "techLandscape": assessment.bg_tech_landscape,
                "painPoints": assessment.bg_pain_points,
                "roadmap": assessment.bg_roadmap,
            },
            "fieldEvidence": assessment.field_evidence,
        }

    return CompanyDetail(
        **summary.model_dump(),
        source_urls=source_urls,
        sources=[
            SourceAttemptResponse(
                id=attempt.id,
                source=attempt.source_type.value,
                address_or_identifier=attempt.request_target,
                status=attempt.status.value,
                attempt_number=attempt.attempt_number,
                usage=(usage or SourceUsage.COLLECTED).value,
                owning_job_id=attempt.owning_job_id,
                failure_code=attempt.failure_code,
                failure_reason=attempt.failure_detail,
                observed_at=attempt.finished_at,
            )
            for attempt, usage in source_rows
        ],
        people=[
            ContactResponse(
                id=contact.id,
                name=contact.name,
                title=contact.title,
                predicted_email=contact.predicted_email,
                email_kind="PREDICTED"
                if contact.predicted_email and contact.is_email_predicted
                else None,
                linkedin_url=contact.linkedin_url,
                decision_making_role=contact.decision_making_role,
                source=_contact_source_label(contact_source_types.get(contact.source_attempt_id)),
            )
            for contact in contacts
        ],
        signals=[
            SignalResponse(
                id=signal.id,
                type=signal.signal_type,
                summary=signal.content,
                observed_at=signal.created_at,
                source_url=signal.source_url,
            )
            for signal in signals
        ],
        opportunity_assessment=assessment_payload,
        canonical_field_states=field_status_snapshot(summary.canonical_fields.model_dump()),
    )


async def get_contact(
    session: AsyncSession, *, company_id: uuid.UUID, contact_id: uuid.UUID
) -> ContactResponse:
    contact = await session.scalar(
        select(Contact).where(Contact.id == contact_id, Contact.company_id == company_id)
    )
    if contact is None:
        raise AppProblem(404, "CONTACT_NOT_FOUND", "Not found", "Contact not found.")
    source_type = None
    if contact.source_attempt_id is not None:
        source_type = await session.scalar(
            select(SourceAttempt.source_type).where(SourceAttempt.id == contact.source_attempt_id)
        )
    return ContactResponse(
        id=contact.id,
        name=contact.name,
        title=contact.title,
        predicted_email=contact.predicted_email,
        email_kind="PREDICTED" if contact.predicted_email and contact.is_email_predicted else None,
        linkedin_url=contact.linkedin_url,
        decision_making_role=contact.decision_making_role,
        source=_contact_source_label(source_type),
    )


def _contact_source_label(source_type: SourceType | None) -> str | None:
    if source_type is None:
        return None
    return {
        SourceType.WEBSITE: "Website",
        SourceType.LINKEDIN: "LinkedIn",
        SourceType.CAREERS: "Careers",
        SourceType.NEWS: "News",
    }.get(source_type)
