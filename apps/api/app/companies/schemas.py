import uuid
from datetime import date, datetime
from typing import Any

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import BudgetSignal, EnrichmentStatus


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )


class CompanyCreate(ApiModel):
    name: str = Field(min_length=1, max_length=500)
    website: AnyHttpUrl | None = None
    linkedin: AnyHttpUrl | None = None

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class CompanyUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=500)
    website: AnyHttpUrl | None = None
    linkedin: AnyHttpUrl | None = None
    facebook: AnyHttpUrl | None = None
    twitter: AnyHttpUrl | None = None
    company_phone: str | None = Field(default=None, max_length=128)
    street: str | None = None
    city: str | None = Field(default=None, max_length=255)
    state: str | None = Field(default=None, max_length=255)
    country: str | None = Field(default=None, max_length=255)
    postcode: str | None = Field(default=None, max_length=64)
    industry: str | None = None
    employee_count: int | None = Field(default=None, ge=0)
    founded_year: int | None = None
    sic_codes: list[str] | None = None
    naics_codes: list[str] | None = None
    keywords: list[str] | None = None
    technologies: list[str] | None = None
    parent_company_name: str | None = None
    retail_locations: int | None = Field(default=None, ge=0)
    annual_revenue_usd: float | None = Field(default=None, ge=0)
    total_funding: float | None = Field(default=None, ge=0)
    latest_funding_round: str | None = None
    latest_funding_amount: float | None = Field(default=None, ge=0)
    last_raised_at: date | None = None
    source_targets: "SourceTargetsUpdate | None" = None

    @model_validator(mode="after")
    def require_one_field(self):
        if not self.model_fields_set:
            raise ValueError("At least one company field must be supplied")
        if "name" in self.model_fields_set and (self.name is None or not self.name.strip()):
            raise ValueError("name must not be blank")
        return self


class SourceTargetsUpdate(ApiModel):
    website: AnyHttpUrl | None = None
    linkedin: AnyHttpUrl | None = None
    careers: AnyHttpUrl | None = None
    news: AnyHttpUrl | None = None

    @model_validator(mode="after")
    def require_one_target(self):
        if not self.model_fields_set:
            raise ValueError("At least one source target must be supplied")
        return self


class SourceTargets(ApiModel):
    website: str | None
    linkedin: str | None
    careers: str | None
    news: str | None


class CompanyBulkDelete(ApiModel):
    company_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @field_validator("company_ids")
    @classmethod
    def company_ids_must_be_unique(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(value) != len(set(value)):
            raise ValueError("companyIds must not contain duplicates")
        return value


class CompanyBulkDeleteResult(ApiModel):
    deleted_count: int
    deleted_company_ids: list[uuid.UUID]


class CanonicalCompanyFields(ApiModel):
    name: str
    website: str | None
    linkedin: str | None
    facebook: str | None
    twitter: str | None
    company_phone: str | None
    street: str | None
    city: str | None
    state: str | None
    country: str | None
    postcode: str | None
    industry: str | None
    employee_count: int | None
    founded_year: int | None
    sic_codes: list[str] | None
    naics_codes: list[str] | None
    keywords: list[str] | None
    technologies: list[str] | None
    parent_company_name: str | None
    retail_locations: int | None
    annual_revenue_usd: float | None
    total_funding: float | None
    latest_funding_round: str | None
    latest_funding_amount: float | None
    last_raised_at: date | None
    fit_score: int | None
    company_stage: str | None
    budget_signal: BudgetSignal | None
    budget_signal_origin: str | None
    potential_fit: list[str] | None
    tech_stack: list[str] | None
    bant_timeline: str | None
    budget_evidence: str | None
    fit_note: str | None
    bg_summary: str | None
    bg_overview: str | None
    bg_business_model: str | None
    bg_market_growth: str | None
    bg_tech_team: str | None
    bg_tech_landscape: str | None
    bg_pain_points: str | None
    bg_roadmap: str | None
    bg_call_brief: str | None


class CompanySummary(ApiModel):
    id: uuid.UUID
    canonical_fields: CanonicalCompanyFields
    additional_fields: dict[str, Any]
    enrichment_status: EnrichmentStatus
    enriched_at: datetime | None
    manually_edited: bool
    active_assessment_id: uuid.UUID | None = None
    assessment_version: int | None = None
    analysis_attempt_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class EnrichmentProgress(ApiModel):
    job_id: uuid.UUID
    job_type: str
    job_status: EnrichmentStatus
    parent_job_id: uuid.UUID | None
    selected_retry_sources: list[str]
    analysis_status: str | None
    analysis_trigger: str | None


class SourceAttemptResponse(ApiModel):
    id: uuid.UUID
    source: str
    address_or_identifier: str | None
    status: str
    attempt_number: int
    usage: str
    owning_job_id: uuid.UUID
    failure_code: str | None
    failure_reason: str | None
    observed_at: datetime | None


class AnalysisAttemptResponse(ApiModel):
    id: uuid.UUID
    job_id: uuid.UUID
    trigger: str
    status: str
    attempt_number: int
    prompt_version: int
    failure_code: str | None
    failure_reason: str | None
    assessment_id: uuid.UUID | None
    created_at: datetime
    finished_at: datetime | None


class ContactResponse(ApiModel):
    id: uuid.UUID
    name: str
    title: str | None
    predicted_email: str | None
    email_kind: str | None
    linkedin_url: str | None
    decision_making_role: str | None
    approach_hint: str | None
    approach_analysis_attempt_id: uuid.UUID | None
    source: str | None = None


class SignalResponse(ApiModel):
    id: uuid.UUID
    type: str
    summary: str
    observed_at: datetime
    source_url: str | None = None


class CompanyDetail(CompanySummary):
    source_targets: SourceTargets
    source_urls: list[str]
    sources: list[SourceAttemptResponse]
    people: list[ContactResponse]
    signals: list[SignalResponse]
    opportunity_assessment: dict[str, Any] | None
    canonical_field_states: dict[str, str]
    enrichment_progress: EnrichmentProgress | None


class EnrichmentJobResponse(ApiModel):
    id: uuid.UUID
    company_id: uuid.UUID
    job_type: str
    parent_job_id: uuid.UUID | None
    status: EnrichmentStatus
    selected_retry_sources: list[str]
    retry_reason: str | None
    result_code: str | None
    failure_code: str | None
    failure_reason: str | None
    baseline_assessment_id: uuid.UUID | None
    active_assessment_id: uuid.UUID | None
    sources: list[SourceAttemptResponse]
    analysis_attempts: list[dict[str, Any]]
    prompt_version: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class CompanyCreated(ApiModel):
    company: CompanySummary
    enrichment_job: EnrichmentJobResponse


class CompanyPage(ApiModel):
    page: int
    page_size: int
    total_items: int
    total_pages: int
    items: list[CompanySummary]
