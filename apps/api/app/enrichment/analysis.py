"""AI adapter orchestration, validation, assessment creation, and atomic promotion.

Runs AI analysis attempts within worker contexts. Validates outputs against Pydantic
opportunity analysis rules matching opportunity-analysis.schema.json.

Exhaustion of automatic retries (default 3 retries, total 4 attempts) completes
the job as FAILED. Any previous valid assessment remains active.

See: specs/001-company-enrichment-mvp/data-model.md §opportunity_assessments
See: specs/001-company-enrichment-mvp/contracts/source-adapters.md §AI
"""

import asyncio
import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.fakes import FakeAiAnalysisAdapter
from app.adapters.protocols import AiProviderRequestError, AnalysisRequest
from app.companies.projections import canonical_fields
from app.enrichment.evidence import build_source_snapshots
from app.enrichment.queue import (
    ClaimedJob,
    finish_job_done,
    finish_job_failed,
    resolve_manual_ai_done,
)
from app.infrastructure.db import SessionFactory
from app.infrastructure.settings import get_settings
from app.models.enums import (
    AiBudgetSignal,
    AnalysisStatus,
    AnalysisTrigger,
    DataOrigin,
    EnrichmentStatus,
    OpportunityType,
    SourceStatus,
)
from app.models.tables import (
    AnalysisAttempt,
    Company,
    Contact,
    EnrichmentJob,
    FieldProvenance,
    JobSourceInput,
    OpportunityAssessment,
    Signal,
    SourceAttempt,
)

logger = logging.getLogger("company_enrichment.enrichment.analysis")


class AiConfigurationError(RuntimeError):
    """Raised when the selected AI provider cannot be initialized."""


class ManualAiRetryError(RuntimeError):
    """Raised when a job is not eligible for a manual AI-only retry."""


class AiOutputContractError(ValueError):
    """Raised when structured output cites evidence outside the request."""


def _automatic_retry_delay(settings, retry_count: int, exc: Exception) -> float:
    """Return bounded provider-directed or exponential delay before the next attempt."""
    if isinstance(exc, (ValidationError, AiOutputContractError)):
        return 0
    maximum = float(settings.ai_retry_max_delay_seconds)
    if isinstance(exc, AiProviderRequestError) and exc.retry_after_seconds is not None:
        return min(maximum, max(0.0, exc.retry_after_seconds))
    base = float(settings.ai_retry_base_delay_seconds)
    return min(maximum, base * (2**retry_count))


@dataclass(frozen=True)
class ClaimedManualAiAttempt:
    attempt_id: uuid.UUID
    attempt_number: int
    job_id: uuid.UUID
    company_id: uuid.UUID
    prompt_snapshot: str
    prompt_version: int
    created_by_user_id: uuid.UUID | None


# ---------------------------------------------------------------------------
# Pydantic validation models matching JSON Schema
# ---------------------------------------------------------------------------


class BackgroundInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str | None = Field(None, max_length=500)
    overview: str | None = Field(None, max_length=5000)
    businessModel: str | None = Field(None, max_length=5000)
    marketGrowth: str | None = Field(None, max_length=5000)
    techTeam: str | None = Field(None, max_length=5000)
    techLandscape: str | None = Field(None, max_length=5000)
    painPoints: str | None = Field(None, max_length=5000)
    roadmap: str | None = Field(None, max_length=5000)


_SUPPORTED_EVIDENCE_FIELD_PATHS = {
    "fitScore",
    "opportunityTypes",
    "budgetSignal",
    "companyStage",
    "techStack",
    "bantTimeline",
    "budgetEvidence",
    "fitNote",
    "callBrief",
    "background.summary",
    "background.overview",
    "background.businessModel",
    "background.marketGrowth",
    "background.techTeam",
    "background.techLandscape",
    "background.painPoints",
    "background.roadmap",
}


class FieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fieldPath: str
    evidenceStatus: str
    confidence: float = Field(..., ge=0, le=1)
    reason: str = Field(..., min_length=1, max_length=1000)
    evidenceRefs: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("fieldPath")
    @classmethod
    def supported_field_path(cls, value: str) -> str:
        if value not in _SUPPORTED_EVIDENCE_FIELD_PATHS:
            raise ValueError("fieldPath is not a supported AI output field")
        return value

    @field_validator("evidenceStatus")
    @classmethod
    def supported_evidence_status(cls, value: str) -> str:
        if value not in {"VERIFIED", "DETECTED", "INFERRED", "UNKNOWN"}:
            raise ValueError("evidenceStatus is unsupported")
        return value

    @model_validator(mode="after")
    def validate_uncertainty(self):
        if len(self.evidenceRefs) != len(set(self.evidenceRefs)):
            raise ValueError("evidenceRefs items must be unique")
        if self.evidenceStatus == "UNKNOWN":
            if self.evidenceRefs or self.confidence != 0:
                raise ValueError("UNKNOWN evidence must have no references and zero confidence")
        elif not self.evidenceRefs:
            raise ValueError("supported or inferred evidence must cite at least one reference")
        return self


class ContactApproach(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contactId: uuid.UUID
    approach: str = Field(..., min_length=1, max_length=2000)
    evidenceRefs: list[str] = Field(..., min_length=1, max_length=20)

    @field_validator("evidenceRefs")
    @classmethod
    def unique_evidence_refs(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("contact approach evidenceRefs items must be unique")
        return value


class OpportunityAnalysisOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fitScore: int = Field(..., ge=0, le=100, strict=True)
    opportunityTypes: list[OpportunityType]
    budgetSignal: AiBudgetSignal
    companyStage: str | None = Field(None, max_length=200)
    techStack: list[str] = Field(default_factory=list, max_length=100)
    bantTimeline: str | None = Field(None, max_length=500)
    budgetEvidence: str | None = Field(None, max_length=2000)
    fitNote: str | None = Field(None, max_length=2000)
    callBrief: str = Field(..., min_length=1, max_length=5000)
    background: BackgroundInfo | None = None
    contactApproaches: list[ContactApproach] = Field(default_factory=list, max_length=100)
    fieldEvidence: list[FieldEvidence] = Field(..., max_length=30)

    @field_validator("opportunityTypes")
    @classmethod
    def unique_opportunity_types(cls, val):
        if len(val) != len(set(val)):
            raise ValueError("opportunityTypes items must be unique")
        return val

    @field_validator("techStack")
    @classmethod
    def validate_tech_stack(cls, val):
        if len(val) != len(set(val)):
            raise ValueError("techStack items must be unique")
        for item in val:
            if len(item) < 1 or len(item) > 120:
                raise ValueError("techStack items must be between 1 and 120 characters")
        return val

    @model_validator(mode="after")
    def validate_field_evidence_coverage(self):
        by_path = {item.fieldPath: item for item in self.fieldEvidence}
        if len(by_path) != len(self.fieldEvidence):
            raise ValueError("fieldEvidence must contain at most one item per fieldPath")

        required_paths = {"fitScore", "opportunityTypes", "budgetSignal", "callBrief"}
        optional_values = {
            "companyStage": self.companyStage,
            "techStack": self.techStack,
            "bantTimeline": self.bantTimeline,
            "budgetEvidence": self.budgetEvidence,
            "fitNote": self.fitNote,
        }
        required_paths.update(path for path, value in optional_values.items() if value)
        if self.background:
            for name, value in self.background.model_dump().items():
                if value:
                    required_paths.add(f"background.{name}")
        missing = sorted(required_paths - by_path.keys())
        if missing:
            raise ValueError(f"fieldEvidence is missing populated fields: {', '.join(missing)}")

        budget_evidence = by_path["budgetSignal"]
        if self.budgetSignal == AiBudgetSignal.UNKNOWN:
            if budget_evidence.evidenceStatus != "UNKNOWN":
                raise ValueError("UNKNOWN budgetSignal requires UNKNOWN field evidence")
        elif budget_evidence.evidenceStatus == "UNKNOWN":
            raise ValueError("known budgetSignal cannot use UNKNOWN field evidence")
        return self

# ---------------------------------------------------------------------------
# AI Analysis Orchestrator
# ---------------------------------------------------------------------------


async def run_ai_analysis(
    claimed: ClaimedJob,
    trigger: AnalysisTrigger = AnalysisTrigger.INITIAL,
    source_snapshots_override: list[dict] | None = None,
) -> None:
    """Orchestrate AI analysis attempts.

    Concurrently loaded successful snapshots are passed to the AI adapter.
    If the response is schema-invalid or adapter times out/errors, it retries
    automatically up to 3 times (total 4 attempts).
    """
    settings = get_settings()

    # Load successful source snapshots.
    completed_attempts = []
    if source_snapshots_override is None:
        completed_attempts = await _load_successful_attempts(claimed.job_id)
    if source_snapshots_override is None and not completed_attempts:
        logger.warning(
            "ai_analysis_skipped_no_completed_sources",
            extra={"job_id": str(claimed.job_id)},
        )
        async with SessionFactory() as session:
            async with session.begin():
                await finish_job_failed(
                    session,
                    job_id=claimed.job_id,
                    company_id=claimed.company_id,
                    failure_code="NO_COMPLETED_SOURCE",
                    failure_detail="No completed source attempts exist for this job.",
                )
        return

    # Build snapshots payload for AnalysisRequest.
    source_snapshots = (
        source_snapshots_override
        if source_snapshots_override is not None
        else _source_snapshots(completed_attempts)
    )
    source_snapshots = await _attach_contact_candidates(claimed.company_id, source_snapshots)

    input_hash = _compute_input_hash(source_snapshots)
    first_attempt_number = await _next_attempt_number(claimed.job_id)

    # Automatic retry loop.
    last_failure_code = "AI_UNKNOWN_ERROR"
    last_failure_detail = "AI analysis could not be completed."
    validation_feedback: list[dict[str, str]] = []

    for retry_count in range(settings.ai_max_retries + 1):
        attempt_number = first_attempt_number + retry_count
        attempt_trigger = (
            trigger if retry_count == 0 else AnalysisTrigger.AUTOMATIC_RETRY
        )
        now = datetime.now(tz=UTC)

        attempt_id = uuid.uuid4()

        # Step 1: Create AnalysisAttempt in WAITING status.
        async with SessionFactory() as session:
            async with session.begin():
                analysis_attempt = AnalysisAttempt(
                    id=attempt_id,
                    job_id=claimed.job_id,
                    trigger=attempt_trigger,
                    status=AnalysisStatus.WAITING,
                    attempt_number=attempt_number,
                    input_snapshot_hash=input_hash,
                    prompt_version=claimed.prompt_version,
                    created_by_user_id=claimed.created_by_user_id,
                    created_at=now,
                )
                session.add(analysis_attempt)

        # Step 2: Transition to RUNNING.
        async with SessionFactory() as session:
            async with session.begin():
                await session.execute(
                    update(AnalysisAttempt)
                    .where(AnalysisAttempt.id == attempt_id)
                    .values(status=AnalysisStatus.RUNNING, started_at=datetime.now(tz=UTC))
                )

        # Step 3: Invoke AI analysis.
        logger.info(
            "ai_attempt_started",
            extra={
                "job_id": str(claimed.job_id),
                "attempt_id": str(attempt_id),
                "attempt_number": attempt_number,
            },
        )

        request = AnalysisRequest(
            attempt_id=attempt_id,
            job_id=claimed.job_id,
            company_id=claimed.company_id,
            prompt_snapshot=claimed.prompt_snapshot,
            prompt_version=claimed.prompt_version,
            source_snapshots=source_snapshots,
            validation_feedback=validation_feedback,
        )

        try:
            adapter = _build_ai_adapter(settings)
            async with asyncio.timeout(settings.ai_timeout_seconds):
                raw_output = await adapter.analyze(request)
            raw_output_serialized = json.dumps(raw_output, sort_keys=True, default=str)
            raw_output_digest = hashlib.sha256(raw_output_serialized.encode()).hexdigest()

            # Step 4: Validate structured AI response.
            validated_output = OpportunityAnalysisOutput.model_validate(raw_output)
            _validate_evidence_references(validated_output, source_snapshots)
            _validate_contact_approaches(validated_output, source_snapshots)

            # Step 5: Successful validation. Create assessment and promote company fields.
            async with SessionFactory() as session:
                async with session.begin():
                    assessment = await _create_and_promote_assessment(
                        session,
                        company_id=claimed.company_id,
                        job_id=claimed.job_id,
                        attempt_id=attempt_id,
                        output=validated_output,
                    )

                    # Update attempt to COMPLETED.
                    await session.execute(
                        update(AnalysisAttempt)
                        .where(AnalysisAttempt.id == attempt_id)
                        .values(
                            status=AnalysisStatus.COMPLETED,
                            raw_output_digest=raw_output_digest,
                            assessment_id=assessment.id,
                            finished_at=datetime.now(tz=UTC),
                        )
                    )

                    # Complete job.
                    await finish_job_done(
                        session,
                        job_id=claimed.job_id,
                        company_id=claimed.company_id,
                        active_assessment_id=assessment.id,
                    )

            logger.info(
                "ai_attempt_succeeded",
                extra={"job_id": str(claimed.job_id), "attempt_id": str(attempt_id)},
            )
            return

        except Exception as exc:
            validation_errors = _contract_validation_errors(exc)
            if validation_errors:
                validation_feedback = validation_errors
            if isinstance(exc, (ValidationError, AiOutputContractError)):
                failure_code = "AI_VALIDATION_FAILED"
                failure_detail = "AI output did not match the structured-output contract."
            elif isinstance(exc, TimeoutError):
                failure_code = "AI_TIMEOUT"
                failure_detail = "AI provider request exceeded the configured timeout."
            elif isinstance(exc, AiConfigurationError):
                failure_code = "AI_CONFIGURATION_ERROR"
                failure_detail = "AI provider is not configured correctly."
            elif isinstance(exc, AiProviderRequestError) and exc.status_code == 429:
                failure_code = "AI_RATE_LIMITED"
                failure_detail = "AI provider is temporarily rate limited."
            else:
                failure_code = "AI_PROVIDER_ERROR"
                failure_detail = "AI provider request failed."

            logger.warning(
                "ai_attempt_failed",
                extra={
                    "job_id": str(claimed.job_id),
                    "attempt_id": str(attempt_id),
                    "failure_code": failure_code,
                    "exception_type": type(exc).__name__,
                    "provider_status": (
                        exc.status_code if isinstance(exc, AiProviderRequestError) else None
                    ),
                    "validation_paths": [
                        item["path"] for item in (validation_errors or [])
                    ],
                },
            )

            last_failure_code = failure_code
            last_failure_detail = failure_detail

            # Record failure in AnalysisAttempt.
            async with SessionFactory() as session:
                async with session.begin():
                    await session.execute(
                        update(AnalysisAttempt)
                        .where(AnalysisAttempt.id == attempt_id)
                        .values(
                            status=AnalysisStatus.FAILED,
                            validation_errors=validation_errors,
                            failure_code=failure_code,
                            failure_detail=failure_detail,
                            finished_at=datetime.now(tz=UTC),
                        )
                    )

            if isinstance(exc, AiConfigurationError) or (
                isinstance(exc, AiProviderRequestError) and not exc.retryable
            ):
                break
            if retry_count < settings.ai_max_retries:
                delay = _automatic_retry_delay(settings, retry_count, exc)
                logger.info(
                    "ai_retry_scheduled",
                    extra={
                        "job_id": str(claimed.job_id),
                        "attempt_id": str(attempt_id),
                        "delay_seconds": delay,
                    },
                )
                if delay > 0:
                    await asyncio.sleep(delay)

    # Automatic retries exhausted. Invalid output is never promoted or replaced by
    # fabricated fallback data; successful source snapshots remain intact.
    logger.error(
        "ai_analysis_retries_exhausted",
        extra={"job_id": str(claimed.job_id), "failure_code": last_failure_code},
    )
    async with SessionFactory() as session:
        async with session.begin():
            await finish_job_failed(
                session,
                job_id=claimed.job_id,
                company_id=claimed.company_id,
                failure_code=last_failure_code,
                failure_detail=last_failure_detail,
            )


async def run_current_company_ai_retry(claimed: ClaimedJob) -> None:
    """Run AI-only reanalysis from current canonical data without refetching sources."""
    source_snapshots = await _build_current_company_snapshot(claimed.company_id)
    if not source_snapshots:
        async with SessionFactory() as session:
            async with session.begin():
                await finish_job_failed(
                    session,
                    job_id=claimed.job_id,
                    company_id=claimed.company_id,
                    failure_code="NO_CURRENT_COMPANY_DATA",
                    failure_detail="No current company data is available for AI analysis.",
                )
        return
    await run_ai_analysis(
        claimed,
        trigger=AnalysisTrigger.MANUAL_AI_RETRY,
        source_snapshots_override=source_snapshots,
    )


async def queue_manual_ai_retry(
    session: AsyncSession,
    *,
    job_id: uuid.UUID,
    created_by_user_id: uuid.UUID,
) -> AnalysisAttempt:
    """Create one durable WAITING AI-only attempt without creating source work."""
    job = await session.scalar(
        select(EnrichmentJob).where(EnrichmentJob.id == job_id).with_for_update()
    )
    if job is None:
        raise ManualAiRetryError("JOB_NOT_FOUND")
    if job.status != EnrichmentStatus.FAILED:
        raise ManualAiRetryError("JOB_NOT_FAILED")

    completed_attempts = await _load_successful_attempts_for_session(session, job_id)
    if not completed_attempts:
        raise ManualAiRetryError("NO_COMPLETED_SOURCE")

    active_attempt = await session.scalar(
        select(AnalysisAttempt.id).where(
            AnalysisAttempt.job_id == job_id,
            AnalysisAttempt.status.in_([AnalysisStatus.WAITING, AnalysisStatus.RUNNING]),
        )
    )
    if active_attempt is not None:
        raise ManualAiRetryError("AI_RETRY_ACTIVE")

    latest_attempt = await session.scalar(
        select(AnalysisAttempt)
        .where(AnalysisAttempt.job_id == job_id)
        .order_by(AnalysisAttempt.attempt_number.desc())
        .limit(1)
    )
    if latest_attempt is None or latest_attempt.status != AnalysisStatus.FAILED:
        raise ManualAiRetryError("NO_TERMINAL_AI_FAILURE")

    attempt = AnalysisAttempt(
        job_id=job.id,
        trigger=AnalysisTrigger.MANUAL_AI_RETRY,
        status=AnalysisStatus.WAITING,
        attempt_number=latest_attempt.attempt_number + 1,
        input_snapshot_hash=_compute_input_hash(_source_snapshots(completed_attempts)),
        prompt_version=job.prompt_version,
        created_by_user_id=created_by_user_id,
        created_at=datetime.now(tz=UTC),
    )
    session.add(attempt)
    await session.flush()
    return attempt


async def claim_next_manual_ai_attempt(
    session: AsyncSession,
) -> ClaimedManualAiAttempt | None:
    row = await session.execute(
        select(AnalysisAttempt, EnrichmentJob)
        .join(EnrichmentJob, EnrichmentJob.id == AnalysisAttempt.job_id)
        .where(
            AnalysisAttempt.trigger == AnalysisTrigger.MANUAL_AI_RETRY,
            AnalysisAttempt.status == AnalysisStatus.WAITING,
            EnrichmentJob.status == EnrichmentStatus.FAILED,
        )
        .order_by(AnalysisAttempt.created_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    result = row.first()
    if result is None:
        return None

    attempt, job = result
    attempt.status = AnalysisStatus.RUNNING
    attempt.started_at = datetime.now(tz=UTC)
    await session.flush()
    return ClaimedManualAiAttempt(
        attempt_id=attempt.id,
        attempt_number=attempt.attempt_number,
        job_id=job.id,
        company_id=job.company_id,
        prompt_snapshot=job.prompt_snapshot,
        prompt_version=job.prompt_version,
        created_by_user_id=attempt.created_by_user_id,
    )


async def run_manual_ai_retry(claimed: ClaimedManualAiAttempt) -> None:
    """Execute one queued AI-only attempt using the job's immutable inputs."""
    completed_attempts = await _load_successful_attempts(claimed.job_id)
    if not completed_attempts:
        await _fail_manual_attempt(
            claimed.attempt_id,
            failure_code="NO_COMPLETED_SOURCE",
            failure_detail="No completed source snapshots are available for AI retry.",
        )
        return

    source_snapshots = await _attach_contact_candidates(
        claimed.company_id, _source_snapshots(completed_attempts)
    )
    request = AnalysisRequest(
        attempt_id=claimed.attempt_id,
        job_id=claimed.job_id,
        company_id=claimed.company_id,
        prompt_snapshot=claimed.prompt_snapshot,
        prompt_version=claimed.prompt_version,
        source_snapshots=source_snapshots,
    )
    settings = get_settings()

    try:
        adapter = _build_ai_adapter(settings)
        async with asyncio.timeout(settings.ai_timeout_seconds):
            raw_output = await adapter.analyze(request)
        serialized = json.dumps(raw_output, sort_keys=True, default=str)
        output_digest = hashlib.sha256(serialized.encode()).hexdigest()
        validated_output = OpportunityAnalysisOutput.model_validate(raw_output)
        _validate_evidence_references(validated_output, source_snapshots)
        _validate_contact_approaches(validated_output, source_snapshots)

        async with SessionFactory() as session:
            async with session.begin():
                job = await session.scalar(
                    select(EnrichmentJob)
                    .where(EnrichmentJob.id == claimed.job_id)
                    .with_for_update()
                )
                if job is None or job.status != EnrichmentStatus.FAILED:
                    raise ManualAiRetryError("JOB_NOT_FAILED")

                assessment = await _create_and_promote_assessment(
                    session,
                    company_id=claimed.company_id,
                    job_id=claimed.job_id,
                    attempt_id=claimed.attempt_id,
                    output=validated_output,
                )
                await session.execute(
                    update(AnalysisAttempt)
                    .where(AnalysisAttempt.id == claimed.attempt_id)
                    .values(
                        status=AnalysisStatus.COMPLETED,
                        raw_output_digest=output_digest,
                        assessment_id=assessment.id,
                        finished_at=datetime.now(tz=UTC),
                    )
                )
                resolved = await resolve_manual_ai_done(
                    session,
                    job_id=claimed.job_id,
                    company_id=claimed.company_id,
                    active_assessment_id=assessment.id,
                )
                if not resolved:
                    raise ManualAiRetryError("JOB_NOT_FAILED")
    except Exception as exc:
        if isinstance(exc, (ValidationError, AiOutputContractError)):
            code = "AI_VALIDATION_FAILED"
            detail = "AI output did not match the structured-output contract."
            validation_errors = _contract_validation_errors(exc)
        elif isinstance(exc, TimeoutError):
            code = "AI_TIMEOUT"
            detail = "AI provider request exceeded the configured timeout."
            validation_errors = None
        elif isinstance(exc, AiConfigurationError):
            code = "AI_CONFIGURATION_ERROR"
            detail = "AI provider is not configured correctly."
            validation_errors = None
        elif isinstance(exc, ManualAiRetryError):
            code = "AI_RETRY_STATE_CHANGED"
            detail = "The job is no longer eligible for AI-only retry."
            validation_errors = None
        else:
            code = "AI_PROVIDER_ERROR"
            detail = "AI provider request failed."
            validation_errors = None
        logger.warning(
            "manual_ai_retry_failed",
            extra={
                "job_id": str(claimed.job_id),
                "attempt_id": str(claimed.attempt_id),
                "failure_code": code,
                "exception_type": type(exc).__name__,
            },
        )
        await _fail_manual_attempt(
            claimed.attempt_id,
            failure_code=code,
            failure_detail=detail,
            validation_errors=validation_errors,
        )


async def _fail_manual_attempt(
    attempt_id: uuid.UUID,
    *,
    failure_code: str,
    failure_detail: str,
    validation_errors: list[dict[str, str]] | None = None,
) -> None:
    async with SessionFactory() as session:
        async with session.begin():
            await session.execute(
                update(AnalysisAttempt)
                .where(
                    AnalysisAttempt.id == attempt_id,
                    AnalysisAttempt.status.in_(
                        [AnalysisStatus.WAITING, AnalysisStatus.RUNNING]
                    ),
                )
                .values(
                    status=AnalysisStatus.FAILED,
                    failure_code=failure_code,
                    failure_detail=failure_detail,
                    validation_errors=validation_errors,
                    finished_at=datetime.now(tz=UTC),
                )
            )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _build_current_company_snapshot(company_id: uuid.UUID) -> list[dict]:
    """Build one auditable evidence snapshot from the latest stored company state."""
    async with SessionFactory() as session:
        company = await session.get(Company, company_id)
        if company is None:
            return []
        manual_override_fields = sorted(
            set(
                (
                    await session.scalars(
                        select(FieldProvenance.field_name).where(
                            FieldProvenance.company_id == company_id,
                            FieldProvenance.origin == DataOrigin.MANUAL,
                        )
                    )
                ).all()
            )
        )
        contacts = list(
            (
                await session.scalars(
                    select(Contact).where(Contact.company_id == company_id)
                )
            ).all()
        )
        signals = list(
            (
                await session.scalars(select(Signal).where(Signal.company_id == company_id))
            ).all()
        )

        updated_at = company.updated_at or company.created_at
        evidence_ref = f"company-current:{company.id}:{updated_at.isoformat()}"
        current_fields = canonical_fields(company).model_dump(
            mode="json",
            by_alias=True,
            exclude={
                # A retry must reassess the latest factual company data. Feeding the previous
                # assessment back as evidence can anchor Gemini to stale conclusions after a
                # manual edit (for example, an old employee count repeated in fitNote).
                "fit_score",
                "company_stage",
                "potential_fit",
                "tech_stack",
                "bant_timeline",
                "budget_evidence",
                "fit_note",
                "bg_summary",
                "bg_overview",
                "bg_business_model",
                "bg_market_growth",
                "bg_tech_team",
                "bg_tech_landscape",
                "bg_pain_points",
                "bg_roadmap",
                "bg_call_brief",
            },
        )
        if company.budget_signal_origin == DataOrigin.AI:
            current_fields.pop("budgetSignal", None)
            current_fields.pop("budgetSignalOrigin", None)
        manual_keys = {_normalized_evidence_key(field) for field in manual_override_fields}
        additional_fields = {
            key: value
            for key, value in (company.additional_fields or {}).items()
            if not _conflicts_with_manual_value(key, manual_keys)
        }
        return [
            {
                "evidence_ref": evidence_ref,
                "source_type": "CURRENT_COMPANY",
                "source_reliability": "LATEST_STORED_RECORD",
                "source_url": company.website,
                "observed_at": updated_at.isoformat(),
                "data_authority": {
                    "canonicalFields": "LATEST_SAVED_VALUES",
                    "manualOverrideFields": manual_override_fields,
                    "priorAiAssessmentIncluded": False,
                },
                "normalized_data": {
                    "canonicalFields": current_fields,
                    "additionalFields": additional_fields,
                },
                "supporting_evidence": {
                    "contacts": [
                        {
                            "contactId": str(contact.id),
                            "name": contact.name,
                            "title": contact.title,
                            "linkedinUrl": contact.linkedin_url,
                            "decisionMakingRole": contact.decision_making_role,
                        }
                        for contact in contacts
                    ],
                    "signals": [
                        {
                            "type": signal.signal_type,
                            "content": signal.content,
                            "eventDate": signal.event_date.isoformat()
                            if signal.event_date
                            else None,
                            "sourceUrl": signal.source_url,
                        }
                        for signal in signals
                    ],
                },
            }
        ]


def _normalized_evidence_key(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _conflicts_with_manual_value(key: str, manual_keys: set[str]) -> bool:
    normalized = _normalized_evidence_key(key)
    return any(
        normalized == manual or normalized.startswith(manual) or manual.startswith(normalized)
        for manual in manual_keys
    )


async def _load_successful_attempts(job_id: uuid.UUID) -> list[SourceAttempt]:
    """Retrieve all successful source attempts linked to this job."""
    async with SessionFactory() as session:
        return await _load_successful_attempts_for_session(session, job_id)


async def _load_successful_attempts_for_session(
    session: AsyncSession, job_id: uuid.UUID
) -> list[SourceAttempt]:
    result = await session.scalars(
        select(SourceAttempt)
        .join(JobSourceInput, JobSourceInput.source_attempt_id == SourceAttempt.id)
        .where(
            JobSourceInput.job_id == job_id,
            SourceAttempt.status == SourceStatus.COMPLETED,
        )
        .order_by(SourceAttempt.source_type.asc(), SourceAttempt.attempt_number.asc())
    )
    return list(result.all())


def _source_snapshots(attempts: list[SourceAttempt]) -> list[dict]:
    return build_source_snapshots(attempts)


async def _attach_contact_candidates(
    company_id: uuid.UUID, source_snapshots: list[dict]
) -> list[dict]:
    """Attach stable contact IDs so AI guidance can be persisted to real contacts only."""
    if not source_snapshots:
        return source_snapshots
    async with SessionFactory() as session:
        contacts = list(
            (
                await session.scalars(
                    select(Contact).where(Contact.company_id == company_id).order_by(Contact.id)
                )
            ).all()
        )
    if not contacts:
        return source_snapshots

    snapshots = [dict(snapshot) for snapshot in source_snapshots]
    refs_by_attempt = {
        str(snapshot.get("source_attempt_id")): snapshot["evidence_ref"]
        for snapshot in snapshots
        if snapshot.get("source_attempt_id")
    }
    fallback_ref = snapshots[0]["evidence_ref"]
    snapshots[0]["contact_candidates"] = [
        {
            "contactId": str(contact.id),
            "name": contact.name,
            "title": contact.title,
            "linkedinUrl": contact.linkedin_url,
            "decisionMakingRole": contact.decision_making_role,
            "evidenceRef": refs_by_attempt.get(str(contact.source_attempt_id), fallback_ref),
        }
        for contact in contacts
    ]
    return snapshots


def _validate_evidence_references(
    output: OpportunityAnalysisOutput,
    source_snapshots: list[dict],
) -> None:
    allowed = {snapshot["evidence_ref"] for snapshot in source_snapshots}
    cited = {
        evidence_ref
        for item in output.fieldEvidence
        for evidence_ref in item.evidenceRefs
    }
    cited.update(
        evidence_ref
        for item in output.contactApproaches
        for evidence_ref in item.evidenceRefs
    )
    unknown = sorted(cited - allowed)
    if unknown:
        raise AiOutputContractError(
            f"AI output cited unknown evidence references: {', '.join(unknown)}"
        )


def _validate_contact_approaches(
    output: OpportunityAnalysisOutput,
    source_snapshots: list[dict],
) -> None:
    expected = {
        str(contact["contactId"])
        for snapshot in source_snapshots
        for contact in snapshot.get("contact_candidates", [])
    }
    actual = {str(item.contactId) for item in output.contactApproaches}
    if len(actual) != len(output.contactApproaches):
        raise AiOutputContractError("AI output returned duplicate contact approach IDs.")
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details = []
        if missing:
            details.append(f"missing contacts: {', '.join(missing)}")
        if unknown:
            details.append(f"unknown contacts: {', '.join(unknown)}")
        raise AiOutputContractError(
            "AI contact approaches do not match supplied contacts (" + "; ".join(details) + ")."
        )


def _compute_input_hash(source_snapshots: list[dict]) -> str:
    """Compute a stable hash of the source snapshots inputs."""
    serialized = json.dumps(source_snapshots, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()


def _build_ai_adapter(settings):
    if settings.ai_provider == "gemini":
        from app.adapters.gemini import GeminiAnalysisAdapter

        try:
            return GeminiAnalysisAdapter(settings)
        except ValueError as exc:
            raise AiConfigurationError("Gemini is not configured.") from exc
    if settings.ai_provider == "mock":
        return FakeAiAnalysisAdapter()
    raise AiConfigurationError("Unsupported AI provider.")


async def _next_attempt_number(job_id: uuid.UUID) -> int:
    async with SessionFactory() as session:
        current = await session.scalar(
            select(func.max(AnalysisAttempt.attempt_number)).where(
                AnalysisAttempt.job_id == job_id
            )
        )
    return (current or 0) + 1


def _safe_validation_errors(exc: ValidationError) -> list[dict[str, str]]:
    return [
        {
            "path": ".".join(str(part) for part in error["loc"]),
            "message": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors()
    ]


def _contract_validation_errors(exc: Exception) -> list[dict[str, str]] | None:
    if isinstance(exc, ValidationError):
        return _safe_validation_errors(exc)
    if isinstance(exc, AiOutputContractError):
        return [{"path": "fieldEvidence.evidenceRefs", "message": str(exc), "type": "value_error"}]
    return None


async def _create_and_promote_assessment(
    session: AsyncSession,
    *,
    company_id: uuid.UUID,
    job_id: uuid.UUID,
    attempt_id: uuid.UUID,
    output: OpportunityAnalysisOutput,
) -> OpportunityAssessment:
    version = await _calculate_next_assessment_version(session, company_id)
    background = output.background
    assessment = OpportunityAssessment(
        id=uuid.uuid4(),
        company_id=company_id,
        job_id=job_id,
        analysis_attempt_id=attempt_id,
        assessment_version=version,
        fit_score=output.fitScore,
        opportunity_types=output.opportunityTypes,
        budget_signal=output.budgetSignal,
        company_stage=output.companyStage,
        tech_stack=output.techStack,
        bant_timeline=output.bantTimeline,
        budget_evidence=output.budgetEvidence,
        fit_note=output.fitNote,
        call_brief=output.callBrief,
        bg_summary=background.summary if background else None,
        bg_overview=background.overview if background else None,
        bg_business_model=background.businessModel if background else None,
        bg_market_growth=background.marketGrowth if background else None,
        bg_tech_team=background.techTeam if background else None,
        bg_tech_landscape=background.techLandscape if background else None,
        bg_pain_points=background.painPoints if background else None,
        bg_roadmap=background.roadmap if background else None,
        field_evidence=[item.model_dump(mode="json") for item in output.fieldEvidence],
    )
    session.add(assessment)
    await session.flush()
    await _promote_company_fields(session, company_id, assessment, attempt_id)
    await _promote_contact_approaches(session, company_id, attempt_id, output.contactApproaches)
    return assessment


async def _calculate_next_assessment_version(
    session: AsyncSession,
    company_id: uuid.UUID,
) -> int:
    """Calculate the next assessment_version increment for the company."""
    stmt = select(OpportunityAssessment.assessment_version).where(
        OpportunityAssessment.company_id == company_id
    )
    result = await session.execute(stmt)
    versions = result.scalars().all()
    if not versions:
        return 1
    return max(versions) + 1


async def _promote_company_fields(
    session: AsyncSession,
    company_id: uuid.UUID,
    assessment: OpportunityAssessment,
    attempt_id: uuid.UUID,
) -> None:
    """Atomically promote assessment fields to the Company table and log provenance."""
    await session.execute(
        update(Company)
        .where(Company.id == company_id)
        .values(
            active_assessment_id=assessment.id,
            fit_score=assessment.fit_score,
            company_stage=assessment.company_stage,
            budget_signal=assessment.budget_signal,
            budget_signal_origin=DataOrigin.AI,
            potential_fit=assessment.opportunity_types,
            tech_stack=assessment.tech_stack,
            bant_timeline=assessment.bant_timeline,
            budget_evidence=assessment.budget_evidence,
            fit_note=assessment.fit_note,
            bg_summary=assessment.bg_summary,
            bg_overview=assessment.bg_overview,
            bg_business_model=assessment.bg_business_model,
            bg_market_growth=assessment.bg_market_growth,
            bg_tech_team=assessment.bg_tech_team,
            bg_tech_landscape=assessment.bg_tech_landscape,
            bg_pain_points=assessment.bg_pain_points,
            bg_roadmap=assessment.bg_roadmap,
            bg_call_brief=assessment.call_brief,
        )
    )

    # Log provenance for AI-promoted fields.
    ai_field_values = {
        "fitScore": assessment.fit_score,
        "opportunityTypes": assessment.opportunity_types,
        "budgetSignal": assessment.budget_signal,
        "companyStage": assessment.company_stage,
        "techStack": assessment.tech_stack,
        "bantTimeline": assessment.bant_timeline,
        "budgetEvidence": assessment.budget_evidence,
        "fitNote": assessment.fit_note,
        "callBrief": assessment.call_brief,
        "bgSummary": assessment.bg_summary,
        "bgOverview": assessment.bg_overview,
        "bgBusinessModel": assessment.bg_business_model,
        "bgMarketGrowth": assessment.bg_market_growth,
        "bgTechTeam": assessment.bg_tech_team,
        "bgTechLandscape": assessment.bg_tech_landscape,
        "bgPainPoints": assessment.bg_pain_points,
        "bgRoadmap": assessment.bg_roadmap,
    }

    now = datetime.now(tz=UTC)
    for field, value in ai_field_values.items():
        if value is None:
            continue
        provenance = FieldProvenance(
            id=uuid.uuid4(),
            company_id=company_id,
            field_name=field,
            origin=DataOrigin.AI,
            analysis_attempt_id=attempt_id,
            observed_at=now,
        )
        session.add(provenance)


async def _promote_contact_approaches(
    session: AsyncSession,
    company_id: uuid.UUID,
    attempt_id: uuid.UUID,
    approaches: list[ContactApproach],
) -> None:
    """Promote validated guidance only to contacts belonging to this company."""
    for item in approaches:
        result = await session.execute(
            update(Contact)
            .where(Contact.id == item.contactId, Contact.company_id == company_id)
            .values(
                approach_hint=item.approach,
                approach_analysis_attempt_id=attempt_id,
            )
        )
        if result.rowcount != 1:
            raise AiOutputContractError(
                f"Contact {item.contactId} is no longer available for approach promotion."
            )
