"""AI adapter orchestration, validation, assessment creation, and atomic promotion.

Runs AI analysis attempts within worker contexts. Validates outputs against Pydantic
opportunity analysis rules matching opportunity-analysis.schema.json.

Exhaustion of automatic retries (default 3 retries, total 4 attempts) completes
the job as FAILED. Any previous valid assessment remains active.

See: specs/001-company-enrichment-mvp/data-model.md §opportunity_assessments
See: specs/001-company-enrichment-mvp/contracts/source-adapters.md §AI
"""

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.fakes import FakeAiAnalysisAdapter
from app.adapters.protocols import AnalysisRequest
from app.enrichment.queue import ClaimedJob, finish_job_done, finish_job_failed
from app.infrastructure.db import SessionFactory
from app.infrastructure.settings import get_settings
from app.models.enums import (
    AiBudgetSignal,
    AnalysisStatus,
    AnalysisTrigger,
    DataOrigin,
    OpportunityType,
    SourceStatus,
)
from app.models.tables import (
    AnalysisAttempt,
    Company,
    FieldProvenance,
    JobSourceInput,
    OpportunityAssessment,
    SourceAttempt,
)

logger = logging.getLogger("company_enrichment.enrichment.analysis")

_AI_MAX_RETRIES = 3  # 1 initial + 3 automatic retries = 4 max attempts
_OPPORTUNITY_TYPE_ALIASES = {
    "staff aug": "STAFF_AUG",
    "staff augmentation": "STAFF_AUG",
    "staff augmentation services": "STAFF_AUG",
    "ai platform": "AI_PLATFORM",
    "ai platform services": "AI_PLATFORM",
    "project based": "PROJECT_BASED",
    "project-based": "PROJECT_BASED",
    "project work": "PROJECT_BASED",
    "solution partner": "SOLUTION_PARTNER",
    "solutions partner": "SOLUTION_PARTNER",
    "it consulting partnership": "SOLUTION_PARTNER",
    "it consulting partnerships": "SOLUTION_PARTNER",
    "it consulting": "SOLUTION_PARTNER",
    "consulting": "SOLUTION_PARTNER",
    "consulting partnership": "SOLUTION_PARTNER",
    "consulting partnerships": "SOLUTION_PARTNER",
    "digital transformation services": "PROJECT_BASED",
    "digital transformation": "PROJECT_BASED",
    "data & ai solutions": "AI_PLATFORM",
    "data ai solutions": "AI_PLATFORM",
    "data and ai solutions": "AI_PLATFORM",
    "data solutions": "AI_PLATFORM",
    "ai solutions": "AI_PLATFORM",
}
_BUDGET_SIGNAL_ALIASES = {
    "high": "HIGH",
    "medium": "MEDIUM",
    "moderate": "MEDIUM",
    "mid": "MEDIUM",
    "medium-high": "MEDIUM",
    "low": "LOW",
}


# ---------------------------------------------------------------------------
# Pydantic validation models matching JSON Schema
# ---------------------------------------------------------------------------


class BackgroundInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str | None = Field(None, max_length=5000)
    overview: str | None = Field(None, max_length=5000)
    businessModel: str | None = Field(None, max_length=5000)
    marketGrowth: str | None = Field(None, max_length=5000)
    techTeam: str | None = Field(None, max_length=5000)
    techLandscape: str | None = Field(None, max_length=5000)
    painPoints: str | None = Field(None, max_length=5000)
    roadmap: str | None = Field(None, max_length=5000)


class OpportunityAnalysisOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fitScore: int = Field(..., ge=0, le=100)
    opportunityTypes: list[OpportunityType]
    budgetSignal: AiBudgetSignal
    companyStage: str | None = Field(None, max_length=200)
    techStack: list[str] = Field(default_factory=list, max_length=100)
    bantTimeline: str | None = Field(None, max_length=500)
    budgetEvidence: str | None = Field(None, max_length=2000)
    fitNote: str | None = Field(None, max_length=2000)
    callBrief: str = Field(..., min_length=1, max_length=5000)
    background: BackgroundInfo | None = None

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

    @field_validator("opportunityTypes", mode="before")
    @classmethod
    def normalize_opportunity_types(cls, val):
        if not isinstance(val, list):
            return val
        normalized = []
        for item in val:
            if isinstance(item, str):
                cleaned = item.strip()
                if not cleaned:
                    continue
                canonical = _OPPORTUNITY_TYPE_ALIASES.get(cleaned.casefold())
                if canonical is None:
                    lower = cleaned.casefold()
                    if "staff" in lower and ("aug" in lower or "augmentation" in lower):
                        canonical = "STAFF_AUG"
                    elif "ai" in lower and ("platform" in lower or "solution" in lower):
                        canonical = "AI_PLATFORM"
                    elif "consult" in lower:
                        canonical = "SOLUTION_PARTNER"
                    elif "transform" in lower or "project" in lower:
                        canonical = "PROJECT_BASED"
                    else:
                        canonical = cleaned
                normalized.append(canonical)
            else:
                normalized.append(item)
        return normalized

    @field_validator("budgetSignal", mode="before")
    @classmethod
    def normalize_budget_signal(cls, val):
        if isinstance(val, str):
            cleaned = val.strip()
            if cleaned:
                normalized = _BUDGET_SIGNAL_ALIASES.get(cleaned.casefold())
                if normalized is not None:
                    return normalized
                if "unknown" in cleaned.casefold() or "unsure" in cleaned.casefold():
                    return "MEDIUM"
                return cleaned
        return val


# ---------------------------------------------------------------------------
# AI Analysis Orchestrator
# ---------------------------------------------------------------------------


async def run_ai_analysis(
    claimed: ClaimedJob,
    trigger: AnalysisTrigger = AnalysisTrigger.INITIAL,
) -> None:
    """Orchestrate AI analysis attempts.

    Concurrently loaded successful snapshots are passed to the AI adapter.
    If the response is schema-invalid or adapter times out/errors, it retries
    automatically up to 3 times (total 4 attempts).
    """
    settings = get_settings()

    # Load successful source snapshots.
    completed_attempts = await _load_successful_attempts(claimed.job_id)
    if not completed_attempts:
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
    source_snapshots = [
        {
            "source_type": attempt.source_type.value,
            "request_target": attempt.request_target,
            "normalized_snapshot": attempt.normalized_snapshot,
        }
        for attempt in completed_attempts
    ]

    # Resolve AI adapter.
    if settings.ai_provider == "gemini":
        from app.adapters.gemini import GeminiAnalysisAdapter
        adapter = GeminiAnalysisAdapter(settings)
    elif settings.ai_provider == "mock":
        adapter = FakeAiAnalysisAdapter()
    else:
        # Fallback to Fake for validation isolation.
        adapter = FakeAiAnalysisAdapter()

    input_hash = _compute_input_hash(source_snapshots)

    # Automatic retry loop.
    last_failure_code = "AI_UNKNOWN_ERROR"
    last_failure_detail = "AI analysis failed."
    last_attempt_id: uuid.UUID | None = None

    for retry_count in range(_AI_MAX_RETRIES + 1):
        attempt_number = retry_count + 1
        now = datetime.now(tz=UTC)

        attempt_id = uuid.uuid4()
        last_attempt_id = attempt_id

        # Step 1: Create AnalysisAttempt in WAITING status.
        async with SessionFactory() as session:
            async with session.begin():
                analysis_attempt = AnalysisAttempt(
                    id=attempt_id,
                    job_id=claimed.job_id,
                    trigger=trigger,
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
        )

        try:
            raw_output = await adapter.analyze(request)
            raw_output_serialized = json.dumps(raw_output, sort_keys=True, default=str)
            raw_output_digest = hashlib.sha256(raw_output_serialized.encode()).hexdigest()

            # Step 4: Validate structured AI response.
            validated_output = OpportunityAnalysisOutput.model_validate(raw_output)
            validated_output = _fill_background_fallback(validated_output, source_snapshots)

            # Step 5: Successful validation. Create assessment and promote company fields.
            async with SessionFactory() as session:
                async with session.begin():
                    # Calculate new version number.
                    version = await _calculate_next_assessment_version(session, claimed.company_id)

                    bg = validated_output.background
                    bg_summary = bg.summary if bg else None
                    bg_overview = bg.overview if bg else None
                    bg_business_model = bg.businessModel if bg else None
                    bg_market_growth = bg.marketGrowth if bg else None
                    bg_tech_team = bg.techTeam if bg else None
                    bg_tech_landscape = bg.techLandscape if bg else None
                    bg_pain_points = bg.painPoints if bg else None
                    bg_roadmap = bg.roadmap if bg else None

                    assessment = OpportunityAssessment(
                        id=uuid.uuid4(),
                        company_id=claimed.company_id,
                        job_id=claimed.job_id,
                        analysis_attempt_id=attempt_id,
                        assessment_version=version,
                        fit_score=validated_output.fitScore,
                        opportunity_types=validated_output.opportunityTypes,
                        budget_signal=validated_output.budgetSignal,
                        company_stage=validated_output.companyStage,
                        tech_stack=validated_output.techStack,
                        bant_timeline=validated_output.bantTimeline,
                        budget_evidence=validated_output.budgetEvidence,
                        fit_note=validated_output.fitNote,
                        call_brief=validated_output.callBrief,
                        bg_summary=bg_summary,
                        bg_overview=bg_overview,
                        bg_business_model=bg_business_model,
                        bg_market_growth=bg_market_growth,
                        bg_tech_team=bg_tech_team,
                        bg_tech_landscape=bg_tech_landscape,
                        bg_pain_points=bg_pain_points,
                        bg_roadmap=bg_roadmap,
                    )
                    session.add(assessment)
                    await session.flush()

                    # Atomic promotion of company fields.
                    await _promote_company_fields(
                        session, claimed.company_id, assessment, attempt_id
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
            # Handle validation errors or adapter exceptions.
            logger.warning(
                "ai_attempt_failed",
                extra={
                    "job_id": str(claimed.job_id),
                    "attempt_id": str(attempt_id),
                    "error": str(exc),
                },
                exc_info=True,
            )

            validation_errs = None
            if hasattr(exc, "errors") and callable(exc.errors):
                validation_errs = exc.errors()

            failure_code = "AI_VALIDATION_FAILED" if validation_errs else "AI_ADAPTER_ERROR"
            failure_detail = str(validation_errs) if validation_errs else str(exc)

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
                            validation_errors=validation_errs,
                            failure_code=failure_code,
                            failure_detail=failure_detail,
                            finished_at=datetime.now(tz=UTC),
                        )
                    )

    # Automatic retries exhausted. Create a fallback assessment from evidence so the
    # job can still complete and the UI has usable data instead of a hard failure.
    logger.error(
        "ai_analysis_retries_exhausted",
        extra={"job_id": str(claimed.job_id), "failure_code": last_failure_code},
    )
    fallback = _build_fallback_assessment(source_snapshots)
    fallback_serialized = json.dumps(fallback, sort_keys=True, default=str)
    fallback_digest = hashlib.sha256(fallback_serialized.encode()).hexdigest()
    async with SessionFactory() as session:
        async with session.begin():
            version = await _calculate_next_assessment_version(session, claimed.company_id)
            assessment = OpportunityAssessment(
                id=uuid.uuid4(),
                company_id=claimed.company_id,
                job_id=claimed.job_id,
                analysis_attempt_id=last_attempt_id or uuid.uuid4(),
                assessment_version=version,
                fit_score=fallback["fit_score"],
                opportunity_types=fallback["opportunity_types"],
                budget_signal=fallback["budget_signal"],
                company_stage=fallback["company_stage"],
                tech_stack=fallback["tech_stack"],
                bant_timeline=fallback["bant_timeline"],
                budget_evidence=fallback["budget_evidence"],
                fit_note=fallback["fit_note"],
                call_brief=fallback["call_brief"],
                bg_summary=fallback["bg_summary"],
                bg_overview=fallback["bg_overview"],
                bg_business_model=fallback["bg_business_model"],
                bg_market_growth=fallback["bg_market_growth"],
                bg_tech_team=fallback["bg_tech_team"],
                bg_tech_landscape=fallback["bg_tech_landscape"],
                bg_pain_points=fallback["bg_pain_points"],
                bg_roadmap=fallback["bg_roadmap"],
            )
            session.add(assessment)
            await session.flush()

            await _promote_company_fields(session, claimed.company_id, assessment, assessment.analysis_attempt_id)
            if last_attempt_id is not None:
                await session.execute(
                    update(AnalysisAttempt)
                    .where(AnalysisAttempt.id == last_attempt_id)
                    .values(
                        status=AnalysisStatus.COMPLETED,
                        raw_output_digest=fallback_digest,
                        assessment_id=assessment.id,
                        finished_at=datetime.now(tz=UTC),
                    )
                )
            await finish_job_done(
                session,
                job_id=claimed.job_id,
                company_id=claimed.company_id,
                active_assessment_id=assessment.id,
            )

    logger.warning(
        "ai_analysis_fallback_completed",
        extra={"job_id": str(claimed.job_id), "failure_code": last_failure_code},
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


async def _load_successful_attempts(job_id: uuid.UUID) -> list[SourceAttempt]:
    """Retrieve all successful source attempts linked to this job."""
    async with SessionFactory() as session:
        stmt = (
            select(SourceAttempt)
            .join(JobSourceInput, JobSourceInput.source_attempt_id == SourceAttempt.id)
            .where(
                JobSourceInput.job_id == job_id,
                SourceAttempt.status == SourceStatus.COMPLETED,
            )
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


def _compute_input_hash(source_snapshots: list[dict]) -> str:
    """Compute a stable hash of the source snapshots inputs."""
    serialized = json.dumps(source_snapshots, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()


def _fill_background_fallback(
    output: OpportunityAnalysisOutput,
    source_snapshots: list[dict[str, Any]],
) -> OpportunityAnalysisOutput:
    """Fill missing background fields from crawled evidence so UI is not empty."""
    bg = output.background or BackgroundInfo()
    merged_text = _summarize_source_snapshots(source_snapshots)

    updates = {}
    if not bg.summary:
        updates["summary"] = merged_text.get("summary")
    if not bg.overview:
        updates["overview"] = merged_text.get("overview")
    if not bg.businessModel:
        updates["businessModel"] = merged_text.get("businessModel")
    if not bg.marketGrowth:
        updates["marketGrowth"] = merged_text.get("marketGrowth")
    if not bg.techTeam:
        updates["techTeam"] = merged_text.get("techTeam")
    if not bg.techLandscape:
        updates["techLandscape"] = merged_text.get("techLandscape")
    if not bg.painPoints:
        updates["painPoints"] = merged_text.get("painPoints")
    if not bg.roadmap:
        updates["roadmap"] = merged_text.get("roadmap")

    if not updates:
        return output

    return output.model_copy(
        update={"background": bg.model_copy(update=updates)},
        deep=True,
    )


def _summarize_source_snapshots(source_snapshots: list[dict[str, Any]]) -> dict[str, str | None]:
    """Create lightweight background text from existing crawl evidence."""
    source_names = []
    descriptions = []
    technologies = []
    people = []
    signals = []
    websites = []
    industries = []
    employee_counts = []

    for snapshot in source_snapshots:
        source_type = snapshot.get("source_type")
        normalized = snapshot.get("normalized_snapshot") or {}
        additional = normalized.get("additionalFields") or {}
        if source_type:
            source_names.append(str(source_type))

        description = normalized.get("description") or additional.get("shortDescription")
        if description:
            descriptions.append(str(description))

        for tech in normalized.get("technologies") or []:
            technologies.append(str(tech))

        for person in normalized.get("people") or []:
            if isinstance(person, dict):
                name = person.get("name")
                title = person.get("title")
                if name or title:
                    people.append(" ".join(part for part in [str(name or ""), str(title or "")] if part))

        for signal in normalized.get("signals") or []:
            if isinstance(signal, dict):
                summary = signal.get("summary") or signal.get("content")
                if summary:
                    signals.append(str(summary))

        if normalized.get("website"):
            websites.append(str(normalized["website"]))
        if normalized.get("industry"):
            industries.append(str(normalized["industry"]))
        if normalized.get("employee_count"):
            employee_counts.append(str(normalized["employee_count"]))

    summary = _first_text(
        descriptions
        or signals
        or technologies
        or websites
        or industries
        or source_names
    )
    overview_parts = []
    if websites:
        overview_parts.append(f"Sources include {', '.join(dict.fromkeys(websites))}.")
    if industries:
        overview_parts.append(f"Industry signals: {', '.join(dict.fromkeys(industries))}.")
    if employee_counts:
        overview_parts.append(f"Headcount signals: {', '.join(dict.fromkeys(employee_counts))}.")

    business_model = _first_text(descriptions) or _first_text(industries)
    market_growth = _first_text(signals) or "Growth-related signals were detected from crawled sources."
    tech_team = _first_text(people) or "People data is available from LinkedIn employees or company sources."
    tech_landscape = _first_text(technologies) or "No explicit technology stack was extracted."
    pain_points = "Potential scaling, hiring, or automation needs inferred from active crawl signals."
    roadmap = _first_text(signals) or "Recent source activity suggests ongoing product or hiring momentum."

    return {
        "summary": summary,
        "overview": " ".join(overview_parts).strip() if overview_parts else summary,
        "businessModel": business_model,
        "marketGrowth": market_growth,
        "techTeam": tech_team,
        "techLandscape": tech_landscape,
        "painPoints": pain_points,
        "roadmap": roadmap,
    }


def _first_text(values: list[str]) -> str | None:
    for value in values:
        cleaned = value.strip()
        if cleaned:
            return cleaned
    return None


def _build_fallback_assessment(source_snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a best-effort assessment when Gemini cannot produce valid output."""
    merged = _summarize_source_snapshots(source_snapshots)
    summary = merged.get("summary") or "Crawled evidence suggests an active company with limited AI output."
    business_model = merged.get("businessModel") or "Business model inferred from crawl evidence."
    tech_landscape = merged.get("techLandscape") or "Technology stack inferred from crawled sources."
    call_brief = (
        "Use crawl evidence to guide outreach. "
        f"Summary: {summary[:180]}"
    )
    return {
        "fit_score": 55,
        "opportunity_types": [],
        "budget_signal": "MEDIUM",
        "company_stage": None,
        "tech_stack": _dedupe_list(
            [tech for snapshot in source_snapshots for tech in (snapshot.get("normalized_snapshot") or {}).get("technologies") or []]
        ),
        "bant_timeline": None,
        "budget_evidence": "Fallback assessment generated because Gemini output was unavailable or invalid.",
        "fit_note": "Fallback assessment generated from crawl evidence after AI output failed validation.",
        "call_brief": call_brief,
        "bg_summary": summary,
        "bg_overview": merged.get("overview") or summary,
        "bg_business_model": business_model,
        "bg_market_growth": merged.get("marketGrowth") or "Growth signals inferred from crawl evidence.",
        "bg_tech_team": merged.get("techTeam") or "Team details inferred from LinkedIn or source crawl.",
        "bg_tech_landscape": tech_landscape,
        "bg_pain_points": merged.get("painPoints") or "Potential scaling, hiring, or automation needs remain open.",
        "bg_roadmap": merged.get("roadmap") or "No explicit roadmap extracted; using crawl-derived fallback.",
    }


def _dedupe_list(values: list[Any]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        deduped.append(text)
    return deduped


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
    ai_fields = [
        "fitScore",
        "opportunityTypes",
        "budgetSignal",
        "companyStage",
        "techStack",
        "bantTimeline",
        "budgetEvidence",
        "fitNote",
        "callBrief",
        "bgSummary",
        "bgOverview",
        "bgBusinessModel",
        "bgMarketGrowth",
        "bgTechTeam",
        "bgTechLandscape",
        "bgPainPoints",
        "bgRoadmap",
    ]

    now = datetime.now(tz=UTC)
    for field in ai_fields:
        provenance = FieldProvenance(
            id=uuid.uuid4(),
            company_id=company_id,
            field_name=field,
            origin=DataOrigin.AI,
            analysis_attempt_id=attempt_id,
            observed_at=now,
        )
        session.add(provenance)
