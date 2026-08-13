import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    AiBudgetSignal,
    AnalysisStatus,
    AnalysisTrigger,
    BudgetSignal,
    DataOrigin,
    EnrichmentStatus,
    ImportRowClassification,
    ImportStatus,
    JobType,
    OpportunityType,
    PromptOrigin,
    RetryOutcome,
    SourceStatus,
    SourceType,
    SourceUsage,
)


def enum_type(enum_class: type, name: str) -> SAEnum:
    return SAEnum(enum_class, name=name, native_enum=True, validate_strings=True)


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)


class Session(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Company(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        CheckConstraint(
            "employee_count IS NULL OR employee_count >= 0", name="employee_nonnegative"
        ),
        CheckConstraint(
            "retail_locations IS NULL OR retail_locations >= 0", name="retail_nonnegative"
        ),
        CheckConstraint(
            "fit_score IS NULL OR (fit_score >= 0 AND fit_score <= 100)", name="fit_range"
        ),
        CheckConstraint(
            "budget_signal_origin IS DISTINCT FROM 'AI' "
            "OR budget_signal IN ('HIGH','MEDIUM','LOW')",
            name="ai_budget_not_unknown",
        ),
        CheckConstraint(
            "budget_signal_origin IS NULL OR budget_signal_origin IN ('IMPORTED','AI','MANUAL')",
            name="budget_origin_imported_or_ai",
        ),
        CheckConstraint(
            "jsonb_typeof(additional_fields) = 'object'", name="additional_fields_object"
        ),
        CheckConstraint(
            "jsonb_typeof(source_targets) = 'object'", name="source_targets_object"
        ),
    )

    name: Mapped[str] = mapped_column(String(500), nullable=False)
    website: Mapped[str | None] = mapped_column(Text)
    linkedin: Mapped[str | None] = mapped_column(Text)
    facebook: Mapped[str | None] = mapped_column(Text)
    twitter: Mapped[str | None] = mapped_column(Text)
    street: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(255))
    state: Mapped[str | None] = mapped_column(String(255))
    country: Mapped[str | None] = mapped_column(String(255))
    postcode: Mapped[str | None] = mapped_column(String(64))
    company_phone: Mapped[str | None] = mapped_column(String(128))

    normalized_name: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    normalized_website_domain: Mapped[str | None] = mapped_column(String(255))
    normalized_linkedin_url: Mapped[str | None] = mapped_column(Text)

    industry: Mapped[str | None] = mapped_column(Text)
    employee_count: Mapped[int | None] = mapped_column(Integer)
    founded_year: Mapped[int | None] = mapped_column(Integer)
    sic_codes: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    naics_codes: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    keywords: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    technologies: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    parent_company_name: Mapped[str | None] = mapped_column(Text)
    retail_locations: Mapped[int | None] = mapped_column(Integer)

    annual_revenue_usd: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    total_funding: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    latest_funding_round: Mapped[str | None] = mapped_column(Text)
    latest_funding_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    last_raised_at: Mapped[date | None] = mapped_column(Date)

    fit_score: Mapped[int | None] = mapped_column(Integer)
    company_stage: Mapped[str | None] = mapped_column(Text)
    budget_signal: Mapped[BudgetSignal | None] = mapped_column(
        enum_type(BudgetSignal, "budget_signal")
    )
    budget_signal_origin: Mapped[DataOrigin | None] = mapped_column(
        enum_type(DataOrigin, "data_origin")
    )
    potential_fit: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    tech_stack: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    bant_timeline: Mapped[str | None] = mapped_column(Text)
    budget_evidence: Mapped[str | None] = mapped_column(Text)
    fit_note: Mapped[str | None] = mapped_column(Text)

    bg_summary: Mapped[str | None] = mapped_column(Text)
    bg_overview: Mapped[str | None] = mapped_column(Text)
    bg_business_model: Mapped[str | None] = mapped_column(Text)
    bg_market_growth: Mapped[str | None] = mapped_column(Text)
    bg_tech_team: Mapped[str | None] = mapped_column(Text)
    bg_tech_landscape: Mapped[str | None] = mapped_column(Text)
    bg_pain_points: Mapped[str | None] = mapped_column(Text)
    bg_roadmap: Mapped[str | None] = mapped_column(Text)
    bg_call_brief: Mapped[str | None] = mapped_column(Text)

    enrichment_status: Mapped[EnrichmentStatus] = mapped_column(
        enum_type(EnrichmentStatus, "enrichment_status"),
        default=EnrichmentStatus.PENDING,
        server_default=EnrichmentStatus.PENDING.value,
        nullable=False,
    )
    enriched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    manually_edited: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    active_assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(
            "opportunity_assessments.id",
            name="fk_companies_active_assessment",
            use_alter=True,
            ondelete="SET NULL",
        )
    )
    additional_fields: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    source_targets: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


Index(
    "uq_companies_normalized_website_domain",
    Company.normalized_website_domain,
    unique=True,
    postgresql_where=Company.normalized_website_domain.is_not(None),
)
Index(
    "uq_companies_normalized_linkedin_url",
    Company.normalized_linkedin_url,
    unique=True,
    postgresql_where=Company.normalized_linkedin_url.is_not(None),
)
Index("ix_companies_status_created", Company.enrichment_status, Company.created_at)


class Import(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "imports"

    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    status: Mapped[ImportStatus] = mapped_column(
        enum_type(ImportStatus, "import_status"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    header_map: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportRow(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "import_rows"
    __table_args__ = (
        UniqueConstraint("import_id", "row_number"),
        CheckConstraint("row_number >= 2", name="row_number_at_least_two"),
        CheckConstraint("jsonb_typeof(raw_values) = 'object'", name="raw_values_object"),
        CheckConstraint(
            "jsonb_typeof(canonical_values) = 'object'", name="canonical_values_object"
        ),
        CheckConstraint(
            "jsonb_typeof(additional_fields) = 'object'", name="row_additional_fields_object"
        ),
    )

    import_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("imports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    classification: Mapped[ImportRowClassification] = mapped_column(
        enum_type(ImportRowClassification, "import_row_classification"), nullable=False
    )
    raw_values: Mapped[dict] = mapped_column(JSONB, nullable=False)
    canonical_values: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    additional_fields: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    reason_code: Mapped[str | None] = mapped_column(String(100))
    reason_detail: Mapped[str | None] = mapped_column(Text)
    existing_company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL")
    )
    created_company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("companies.id", ondelete="SET NULL")
    )


class PromptConfiguration(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "prompt_configurations"

    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    origin: Mapped[PromptOrigin] = mapped_column(
        enum_type(PromptOrigin, "prompt_origin"), nullable=False
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


Index(
    "uq_prompt_configurations_one_active",
    PromptConfiguration.is_active,
    unique=True,
    postgresql_where=PromptConfiguration.is_active.is_(True),
)


class EnrichmentJob(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "enrichment_jobs"
    __table_args__ = (
        CheckConstraint(
            "(job_type = 'INITIAL' AND parent_job_id IS NULL) OR "
            "(job_type IN ('SOURCE_RETRY','AI_RETRY') AND parent_job_id IS NOT NULL)",
            name="job_parent_matches_type",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    job_type: Mapped[JobType] = mapped_column(enum_type(JobType, "job_type"), nullable=False)
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("enrichment_jobs.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[EnrichmentStatus] = mapped_column(
        enum_type(EnrichmentStatus, "job_status"),
        nullable=False,
        default=EnrichmentStatus.PENDING,
    )
    retry_outcome: Mapped[RetryOutcome | None] = mapped_column(
        enum_type(RetryOutcome, "retry_outcome")
    )
    selected_retry_sources: Mapped[list[str]] = mapped_column(
        ARRAY(String), nullable=False, default=list, server_default="{}"
    )
    retry_reason: Mapped[str | None] = mapped_column(Text)
    baseline_assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunity_assessments.id", use_alter=True, ondelete="RESTRICT")
    )
    prompt_configuration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("prompt_configurations.id", ondelete="RESTRICT"), nullable=False
    )
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_snapshot: Mapped[str] = mapped_column(Text, nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String(100))
    failure_detail: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


Index("ix_enrichment_jobs_runnable", EnrichmentJob.status, EnrichmentJob.created_at)


class SourceAttempt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "source_attempts"
    __table_args__ = (
        UniqueConstraint("owning_job_id", "source_type", "attempt_number"),
        CheckConstraint("attempt_number > 0", name="attempt_number_positive"),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    owning_job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("enrichment_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    source_type: Mapped[SourceType] = mapped_column(
        enum_type(SourceType, "source_type"), nullable=False
    )
    status: Mapped[SourceStatus] = mapped_column(
        enum_type(SourceStatus, "source_status"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    request_target: Mapped[str | None] = mapped_column(Text)
    raw_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    normalized_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    snapshot_hash: Mapped[str | None] = mapped_column(String(64))
    failure_code: Mapped[str | None] = mapped_column(String(100))
    failure_detail: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobSourceInput(Base):
    __tablename__ = "job_source_inputs"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("enrichment_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    source_attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source_attempts.id", ondelete="RESTRICT"), primary_key=True
    )
    usage: Mapped[SourceUsage] = mapped_column(
        enum_type(SourceUsage, "source_usage"), nullable=False
    )
    source_type: Mapped[SourceType] = mapped_column(
        enum_type(SourceType, "job_input_source_type"), nullable=False
    )


class AnalysisAttempt(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "analysis_attempts"
    __table_args__ = (
        UniqueConstraint("job_id", "attempt_number"),
        CheckConstraint("attempt_number > 0", name="analysis_attempt_positive"),
    )

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("enrichment_jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    trigger: Mapped[AnalysisTrigger] = mapped_column(
        enum_type(AnalysisTrigger, "analysis_trigger"), nullable=False
    )
    status: Mapped[AnalysisStatus] = mapped_column(
        enum_type(AnalysisStatus, "analysis_status"), nullable=False
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    input_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_output_digest: Mapped[str | None] = mapped_column(String(64))
    validation_errors: Mapped[list | None] = mapped_column(JSONB)
    failure_code: Mapped[str | None] = mapped_column(String(100))
    failure_detail: Mapped[str | None] = mapped_column(Text)
    assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("opportunity_assessments.id", use_alter=True, ondelete="RESTRICT")
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OpportunityAssessment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "opportunity_assessments"
    __table_args__ = (
        UniqueConstraint("analysis_attempt_id"),
        UniqueConstraint("company_id", "assessment_version"),
        CheckConstraint("fit_score >= 0 AND fit_score <= 100", name="assessment_fit_range"),
        CheckConstraint(
            "budget_signal IN ('HIGH','MEDIUM','LOW','UNKNOWN')",
            name="assessment_budget_allowed",
        ),
    )

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("enrichment_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    analysis_attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("analysis_attempts.id", use_alter=True, ondelete="RESTRICT"), nullable=False
    )
    assessment_version: Mapped[int] = mapped_column(Integer, nullable=False)
    fit_score: Mapped[int] = mapped_column(Integer, nullable=False)
    opportunity_types: Mapped[list[OpportunityType]] = mapped_column(
        ARRAY(enum_type(OpportunityType, "opportunity_type")), nullable=False
    )
    budget_signal: Mapped[AiBudgetSignal] = mapped_column(
        enum_type(AiBudgetSignal, "assessment_budget_signal"), nullable=False
    )
    company_stage: Mapped[str | None] = mapped_column(Text)
    tech_stack: Mapped[list[str] | None] = mapped_column(ARRAY(String))
    bant_timeline: Mapped[str | None] = mapped_column(Text)
    budget_evidence: Mapped[str | None] = mapped_column(Text)
    fit_note: Mapped[str | None] = mapped_column(Text)
    call_brief: Mapped[str] = mapped_column(Text, nullable=False)
    bg_summary: Mapped[str | None] = mapped_column(Text)
    bg_overview: Mapped[str | None] = mapped_column(Text)
    bg_business_model: Mapped[str | None] = mapped_column(Text)
    bg_market_growth: Mapped[str | None] = mapped_column(Text)
    bg_tech_team: Mapped[str | None] = mapped_column(Text)
    bg_tech_landscape: Mapped[str | None] = mapped_column(Text)
    bg_pain_points: Mapped[str | None] = mapped_column(Text)
    bg_roadmap: Mapped[str | None] = mapped_column(Text)
    field_evidence: Mapped[list[dict]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FieldProvenance(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "field_provenance"

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    field_name: Mapped[str] = mapped_column(String(255), nullable=False)
    origin: Mapped[DataOrigin] = mapped_column(enum_type(DataOrigin, "provenance_origin"))
    source_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_attempts.id", ondelete="RESTRICT")
    )
    analysis_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analysis_attempts.id", ondelete="RESTRICT")
    )
    import_row_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("import_rows.id", ondelete="RESTRICT")
    )
    source_url: Mapped[str | None] = mapped_column(Text)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confidence: Mapped[float | None] = mapped_column(Float)


class Contact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "contacts"

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str | None] = mapped_column(Text)
    linkedin_url: Mapped[str | None] = mapped_column(Text)
    predicted_email: Mapped[str | None] = mapped_column(String(320))
    is_email_predicted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    decision_making_role: Mapped[str | None] = mapped_column(Text)
    approach_hint: Mapped[str | None] = mapped_column(Text)
    approach_analysis_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("analysis_attempts.id", ondelete="SET NULL")
    )
    source_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_attempts.id", ondelete="RESTRICT")
    )


class Signal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "signals"

    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    signal_type: Mapped[str] = mapped_column(String(100), nullable=False)
    event_date: Mapped[date | None] = mapped_column(Date)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    verification_state: Mapped[str | None] = mapped_column(String(100))
    source_url: Mapped[str | None] = mapped_column(Text)
    source_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_attempts.id", ondelete="RESTRICT")
    )


class ProviderThrottleState(Base):
    __tablename__ = "provider_throttle_state"
    __table_args__ = (CheckConstraint("active_leases >= 0", name="active_leases_nonnegative"),)

    provider: Mapped[str] = mapped_column(String(50), primary_key=True)
    active_leases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_request_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class ProviderThrottleLease(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "provider_throttle_leases"

    source_attempt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source_attempts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
