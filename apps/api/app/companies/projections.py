from decimal import Decimal

from app.companies.schemas import (
    CanonicalCompanyFields,
    CompanySummary,
    EnrichmentJobResponse,
)
from app.models.tables import Company, EnrichmentJob, OpportunityAssessment


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def canonical_fields(company: Company) -> CanonicalCompanyFields:
    return CanonicalCompanyFields(
        name=company.name,
        website=company.website,
        linkedin=company.linkedin,
        facebook=company.facebook,
        twitter=company.twitter,
        company_phone=company.company_phone,
        street=company.street,
        city=company.city,
        state=company.state,
        country=company.country,
        postcode=company.postcode,
        industry=company.industry,
        employee_count=company.employee_count,
        founded_year=company.founded_year,
        sic_codes=company.sic_codes,
        naics_codes=company.naics_codes,
        keywords=company.keywords,
        technologies=company.technologies,
        parent_company_name=company.parent_company_name,
        retail_locations=company.retail_locations,
        annual_revenue_usd=_number(company.annual_revenue_usd),
        total_funding=_number(company.total_funding),
        latest_funding_round=company.latest_funding_round,
        latest_funding_amount=_number(company.latest_funding_amount),
        last_raised_at=company.last_raised_at,
        fit_score=company.fit_score,
        company_stage=company.company_stage,
        budget_signal=company.budget_signal,
        budget_signal_origin=company.budget_signal_origin.value
        if company.budget_signal_origin
        else None,
        potential_fit=company.potential_fit,
        tech_stack=company.tech_stack,
        bant_timeline=company.bant_timeline,
        budget_evidence=company.budget_evidence,
        fit_note=company.fit_note,
        bg_summary=company.bg_summary,
        bg_overview=company.bg_overview,
        bg_business_model=company.bg_business_model,
        bg_market_growth=company.bg_market_growth,
        bg_tech_team=company.bg_tech_team,
        bg_tech_landscape=company.bg_tech_landscape,
        bg_pain_points=company.bg_pain_points,
        bg_roadmap=company.bg_roadmap,
        bg_call_brief=company.bg_call_brief,
    )


def company_summary(
    company: Company, assessment: OpportunityAssessment | None = None
) -> CompanySummary:
    return CompanySummary(
        id=company.id,
        canonical_fields=canonical_fields(company),
        additional_fields=company.additional_fields or {},
        enrichment_status=company.enrichment_status,
        enriched_at=company.enriched_at,
        manually_edited=company.manually_edited,
        active_assessment_id=company.active_assessment_id,
        assessment_version=assessment.assessment_version if assessment else None,
        analysis_attempt_id=assessment.analysis_attempt_id if assessment else None,
        created_at=company.created_at,
        updated_at=company.updated_at,
    )


def enrichment_job(job: EnrichmentJob, company: Company) -> EnrichmentJobResponse:
    return EnrichmentJobResponse(
        id=job.id,
        company_id=job.company_id,
        job_type=job.job_type.value,
        parent_job_id=job.parent_job_id,
        status=job.status,
        selected_retry_sources=job.selected_retry_sources,
        retry_reason=job.retry_reason,
        result_code=job.retry_outcome.value if job.retry_outcome else None,
        failure_code=job.failure_code,
        failure_reason=job.failure_detail,
        baseline_assessment_id=job.baseline_assessment_id,
        active_assessment_id=company.active_assessment_id,
        sources=[],
        analysis_attempts=[],
        prompt_version=job.prompt_version,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )
