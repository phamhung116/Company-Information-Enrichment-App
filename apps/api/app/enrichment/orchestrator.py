"""INITIAL and selective SOURCE_RETRY orchestration for source collection.

Workflow per spec.md §US2 / plan.md §Initial enrichment and completion:

1. Resolve source targets from company (website, linkedin URLs).
   - If no target exists for a source, create a SKIPPED attempt immediately.
2. For each source with a valid target, create a WAITING SourceAttempt,
   then CRAWLING, then call the adapter concurrently.
3. Persist raw + normalized snapshots for COMPLETED attempts.
4. Persist failure for FAILED attempts.
5. After all sources finish, apply the merge/precedence pass.
6. Evaluate completion policy:
   - At least 1 COMPLETED source + valid AI → DONE
   - No COMPLETED source (including name-only) → FAILED
7. Wire AI analysis (T036 entry point called here when ≥1 COMPLETED).

Source attempts are independent and run concurrently. Failure of one source
does not prevent others from running. Each attempt is immutable once terminal.

See: specs/001-company-enrichment-mvp/plan.md §Initial enrichment and completion
See: specs/001-company-enrichment-mvp/data-model.md §source_attempts
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.protocols import (
    CareersAdapter,
    FailureCode,
    LinkedInAdapter,
    NewsAdapter,
    RecoveryAdapter,
    SourceRequest,
    SourceResult,
    WebsiteAdapter,
    failed_result,
)
from app.companies.source_targets import resolve_source_targets
from app.enrichment.merge import (
    apply_financial_extraction,
    apply_source_merge,
    persist_source_attempt_completed,
    persist_source_attempt_failed,
    persist_source_attempt_skipped,
)
from app.enrichment.queue import ClaimedJob, finish_job_failed, finish_source_retry_no_change
from app.enrichment.validation import validate_company_for_recovery
from app.infrastructure.db import SessionFactory
from app.models.enums import JobType, SourceStatus, SourceType, SourceUsage
from app.models.tables import Company, JobSourceInput, SourceAttempt

logger = logging.getLogger("company_enrichment.enrichment.orchestrator")

# Per-attempt wall-clock deadline (seconds). Keeps adapter from running forever.
_SOURCE_DEADLINE_SECONDS = 180.0


# ---------------------------------------------------------------------------
# Adapter registry
# ---------------------------------------------------------------------------


@dataclass
class AdapterSet:
    """Container for all source adapters injected into the orchestrator."""

    website: WebsiteAdapter | None = None
    linkedin: LinkedInAdapter | None = None
    careers: CareersAdapter | None = None
    news: NewsAdapter | None = None
    recovery: RecoveryAdapter | None = None


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


class InitialJobOrchestrator:
    """Orchestrates initial or explicitly selected retry source collection.

    Each source adapter is called concurrently. Partial success is preserved:
    if website COMPLETES and linkedin FAILS, the website data survives.

    Usage:
        orchestrator = InitialJobOrchestrator(adapters=AdapterSet(...))
        await orchestrator.run(claimed_job)
    """

    def __init__(self, adapters: AdapterSet) -> None:
        self._adapters = adapters

    async def run(self, claimed: ClaimedJob) -> None:
        """Execute initial collection or only the selected retry sources.

        Fetches company, creates source attempts, collects sources concurrently,
        merges results, and calls finish_job_done or finish_job_failed.

        This method opens its own short transactions per phase to keep each DB
        operation bounded and not hold a single transaction across long-running
        HTTP calls.
        """
        logger.info(
            "orchestrator_start",
            extra={"job_id": str(claimed.job_id), "company_id": str(claimed.company_id)},
        )

        # Phase 1: Load company and create source attempts.
        attempt_specs = await self._create_source_attempts(claimed)

        # Phase 2: Run adapters concurrently.
        results = await self._run_adapters_concurrently(attempt_specs, claimed)

        # Phase 3: Persist results and merge.
        completed_attempt_ids = await self._persist_results(attempt_specs, results, claimed)

        # Phase 4: Apply canonical field merge from COMPLETED attempts.
        if completed_attempt_ids:
            async with SessionFactory() as session:
                async with session.begin():
                    await self._run_merge(session, claimed, completed_attempt_ids)

        # Phase 4.25: Run a financial-only extraction pass from website corpus.
        if completed_attempt_ids:
            async with SessionFactory() as session:
                async with session.begin():
                    await self._run_financial_extraction(session, claimed, completed_attempt_ids)

        # Phase 4.5: Run LLM recovery to fill missing canonical fields.
        if completed_attempt_ids and self._adapters.recovery:
            async with SessionFactory() as session:
                async with session.begin():
                    should_recover = await self._run_validation_and_recovery(
                        session,
                        claimed,
                        completed_attempt_ids,
                    )
                    if should_recover:
                        await self._run_recovery(session, claimed, completed_attempt_ids)

        # Phase 5: Register new attempts and unchanged successful source snapshots.
        all_attempt_ids = [spec.attempt_id for spec in attempt_specs]
        await self._register_job_source_inputs(claimed, all_attempt_ids)
        reused_attempt_ids = await self._register_reused_source_inputs(claimed)

        # Phase 6: Evaluate completion and delegate to AI (T036 hook).
        has_completed = bool(completed_attempt_ids)
        await self._evaluate_completion(
            claimed,
            has_completed=has_completed,
            has_reused=bool(reused_attempt_ids),
        )

    # ------------------------------------------------------------------
    # Phase 1 – Create source attempts
    # ------------------------------------------------------------------

    async def _create_source_attempts(self, claimed: ClaimedJob) -> list["_AttemptSpec"]:
        """Load company and create SourceAttempt rows in WAITING state."""
        async with SessionFactory() as session:
            async with session.begin():
                company = await session.get(Company, claimed.company_id)
                if company is None:
                    raise RuntimeError(
                        f"Company {claimed.company_id} not found for job {claimed.job_id}"
                    )

                specs: list[_AttemptSpec] = []
                deadline = datetime.now(tz=UTC) + timedelta(seconds=_SOURCE_DEADLINE_SECONDS)

                selected = set(claimed.selected_retry_sources)
                for source_type, target, adapter in self._source_targets(company):
                    if (
                        claimed.job_type == JobType.SOURCE_RETRY
                        and source_type.value not in selected
                    ):
                        continue
                    attempt = SourceAttempt(
                        company_id=claimed.company_id,
                        owning_job_id=claimed.job_id,
                        source_type=source_type,
                        status=SourceStatus.WAITING,
                        attempt_number=1,
                        request_target=target,
                    )
                    session.add(attempt)
                    await session.flush()

                    specs.append(
                        _AttemptSpec(
                            attempt_id=attempt.id,
                            source_type=source_type,
                            target=target,
                            adapter=adapter,
                            deadline=deadline,
                            has_target=target is not None,
                        )
                    )

        return specs

    def _source_targets(self, company: Company) -> list[tuple[SourceType, str | None, Any]]:
        """Return (source_type, target_url, adapter) for all configured sources."""
        targets = resolve_source_targets(company)
        return [
            (SourceType.WEBSITE, targets["website"], self._adapters.website),
            (SourceType.LINKEDIN, targets["linkedin"], self._adapters.linkedin),
            (SourceType.CAREERS, targets["careers"], self._adapters.careers),
            (SourceType.NEWS, targets["news"], self._adapters.news),
        ]

    # ------------------------------------------------------------------
    # Phase 2 – Run adapters concurrently
    # ------------------------------------------------------------------

    async def _run_adapters_concurrently(
        self,
        specs: list["_AttemptSpec"],
        claimed: ClaimedJob,
    ) -> dict[uuid.UUID, SourceResult]:
        """Run each adapter concurrently, returning a map of attempt_id → result."""

        async def _collect_one(spec: "_AttemptSpec") -> tuple[uuid.UUID, SourceResult | None]:
            if not spec.has_target:
                return spec.attempt_id, None  # will be SKIPPED
            if spec.adapter is None:
                return spec.attempt_id, failed_result(
                    spec.source_type,
                    failure_code=FailureCode.SOURCE_AUTH_REQUIRED,
                    failure_detail="The source adapter is not configured.",
                    observed_at=datetime.now(tz=UTC),
                )

            request = SourceRequest(
                attempt_id=spec.attempt_id,
                company_id=claimed.company_id,
                source_type=spec.source_type,
                target=spec.target,
                deadline=spec.deadline,
            )

            # Transition attempt to CRAWLING before calling adapter.
            await self._mark_crawling(spec.attempt_id)

            try:
                result = await spec.adapter.collect(request)
            except Exception as exc:
                logger.exception(
                    "adapter_unexpected_error",
                    extra={
                        "source_type": spec.source_type.value,
                        "attempt_id": str(spec.attempt_id),
                        "error": type(exc).__name__,
                    },
                )
                result = failed_result(
                    spec.source_type,
                    failure_code=FailureCode.SOURCE_UNAVAILABLE,
                    failure_detail=f"Unexpected adapter error: {type(exc).__name__}",
                    observed_at=datetime.now(tz=UTC),
                )
            return spec.attempt_id, result

        tasks = [_collect_one(spec) for spec in specs]
        raw = await asyncio.gather(*tasks, return_exceptions=False)
        return {attempt_id: result for attempt_id, result in raw if result is not None}

    async def _mark_crawling(self, attempt_id: uuid.UUID) -> None:
        """Transition a source attempt from WAITING to CRAWLING."""
        from sqlalchemy import update

        async with SessionFactory() as session:
            async with session.begin():
                await session.execute(
                    update(SourceAttempt)
                    .where(
                        SourceAttempt.id == attempt_id,
                        SourceAttempt.status == SourceStatus.WAITING,
                    )
                    .values(
                        status=SourceStatus.CRAWLING,
                        started_at=datetime.now(tz=UTC),
                    )
                )

    # ------------------------------------------------------------------
    # Phase 3 – Persist results
    # ------------------------------------------------------------------

    async def _persist_results(
        self,
        specs: list["_AttemptSpec"],
        results: dict[uuid.UUID, SourceResult],
        claimed: ClaimedJob,
    ) -> list[uuid.UUID]:
        """Persist adapter results and return IDs of COMPLETED attempts."""
        completed_ids: list[uuid.UUID] = []

        for spec in specs:
            result = results.get(spec.attempt_id)

            async with SessionFactory() as session:
                async with session.begin():
                    attempt = await session.get(SourceAttempt, spec.attempt_id)
                    if attempt is None:
                        continue

                    if result is None:
                        # No target → SKIPPED
                        await persist_source_attempt_skipped(
                            session,
                            attempt=attempt,
                            failure_code=FailureCode.SOURCE_INVALID_INPUT,
                            failure_detail="No URL available for this source type.",
                        )
                        logger.info(
                            "source_skipped",
                            extra={
                                "source_type": spec.source_type.value,
                                "attempt_id": str(spec.attempt_id),
                                "reason": "no_target",
                            },
                        )

                    elif result.outcome == "SUCCEEDED":
                        await persist_source_attempt_completed(
                            session,
                            attempt=attempt,
                            candidate_fields=result.candidate_fields,
                            evidence=result.evidence,
                            observed_at=result.observed_at,
                        )
                        completed_ids.append(spec.attempt_id)
                        logger.info(
                            "source_completed",
                            extra={
                                "source_type": spec.source_type.value,
                                "attempt_id": str(spec.attempt_id),
                            },
                        )

                    elif result.outcome == "SKIPPED":
                        await persist_source_attempt_skipped(
                            session,
                            attempt=attempt,
                            failure_code=result.failure_code.value
                            if result.failure_code
                            else FailureCode.SOURCE_NO_DATA,
                            failure_detail=result.failure_detail or "No useful data.",
                        )
                        logger.info(
                            "source_skipped",
                            extra={
                                "source_type": spec.source_type.value,
                                "attempt_id": str(spec.attempt_id),
                            },
                        )

                    else:  # FAILED
                        await persist_source_attempt_failed(
                            session,
                            attempt=attempt,
                            failure_code=result.failure_code.value
                            if result.failure_code
                            else "SOURCE_UNAVAILABLE",
                            failure_detail=result.failure_detail or "Unknown failure.",
                        )
                        logger.warning(
                            "source_failed",
                            extra={
                                "source_type": spec.source_type.value,
                                "attempt_id": str(spec.attempt_id),
                                "failure_code": result.failure_code.value
                                if result.failure_code
                                else None,
                            },
                        )

        return completed_ids

    # ------------------------------------------------------------------
    # Phase 4 – Merge
    # ------------------------------------------------------------------

    async def _run_merge(
        self,
        session: AsyncSession,
        claimed: ClaimedJob,
        completed_attempt_ids: list[uuid.UUID],
    ) -> None:
        """Load COMPLETED SourceAttempt objects and run the merge pass."""
        from sqlalchemy import select

        rows = await session.execute(
            select(SourceAttempt).where(SourceAttempt.id.in_(completed_attempt_ids))
        )
        completed_attempts = list(rows.scalars().all())
        await apply_source_merge(
            session,
            company_id=claimed.company_id,
            completed_attempts=completed_attempts,
        )

    async def _run_recovery(
        self,
        session: AsyncSession,
        claimed: ClaimedJob,
        completed_attempt_ids: list[uuid.UUID],
    ) -> None:
        """Load COMPLETED SourceAttempt objects and run the LLM recovery pass."""
        from sqlalchemy import select

        from app.enrichment.recovery import run_llm_recovery

        rows = await session.execute(
            select(SourceAttempt).where(SourceAttempt.id.in_(completed_attempt_ids))
        )
        completed_attempts = list(rows.scalars().all())
        await run_llm_recovery(
            session,
            company_id=claimed.company_id,
            completed_attempts=completed_attempts,
            adapter=self._adapters.recovery,
        )

    async def _run_financial_extraction(
        self,
        session: AsyncSession,
        claimed: ClaimedJob,
        completed_attempt_ids: list[uuid.UUID],
    ) -> None:
        """Run the financial-only extraction pass from completed website corpus."""
        from sqlalchemy import select

        rows = await session.execute(
            select(SourceAttempt).where(SourceAttempt.id.in_(completed_attempt_ids))
        )
        completed_attempts = list(rows.scalars().all())
        await apply_financial_extraction(
            session,
            company_id=claimed.company_id,
            completed_attempts=completed_attempts,
        )

    async def _run_validation_and_recovery(
        self,
        session: AsyncSession,
        claimed: ClaimedJob,
        completed_attempt_ids: list[uuid.UUID],
    ) -> bool:
        """Validate merged company state and decide whether recovery is needed."""
        from sqlalchemy import select

        from app.models.tables import Company

        company_row = await session.execute(select(Company).where(Company.id == claimed.company_id))
        company = company_row.scalar_one_or_none()
        if company is None:
            return False

        validation = validate_company_for_recovery(company)
        if not validation.needs_recovery:
            logger.info(
                "orchestrator_validation_clean",
                extra={"company_id": str(claimed.company_id), "job_id": str(claimed.job_id)},
            )
            return False

        logger.info(
            "orchestrator_validation_needs_recovery",
            extra={
                "company_id": str(claimed.company_id),
                "job_id": str(claimed.job_id),
                "missing_fields": validation.missing_fields,
                "issue_count": len(validation.issues),
            },
        )
        return True

    # ------------------------------------------------------------------
    # Phase 5 – Register job_source_inputs
    # ------------------------------------------------------------------

    async def _register_job_source_inputs(
        self,
        claimed: ClaimedJob,
        attempt_ids: list[uuid.UUID],
    ) -> None:
        """Create JobSourceInput rows linking the job to each attempt."""
        if not attempt_ids:
            return

        async with SessionFactory() as session:
            async with session.begin():
                # Load attempts to get source_type.
                rows = await session.execute(
                    select(SourceAttempt).where(SourceAttempt.id.in_(attempt_ids))
                )
                attempts = list(rows.scalars().all())

                for attempt in attempts:
                    session.add(
                        JobSourceInput(
                            job_id=claimed.job_id,
                            source_attempt_id=attempt.id,
                            usage=(
                                SourceUsage.RETRIED
                                if claimed.job_type == JobType.SOURCE_RETRY
                                else SourceUsage.COLLECTED
                            ),
                            source_type=attempt.source_type,
                        )
                    )

    async def _register_reused_source_inputs(self, claimed: ClaimedJob) -> list[uuid.UUID]:
        """Link unchanged latest COMPLETED snapshots without calling their adapters again."""
        if claimed.job_type != JobType.SOURCE_RETRY:
            return []

        selected = set(claimed.selected_retry_sources)
        async with SessionFactory() as session:
            async with session.begin():
                company = await session.get(Company, claimed.company_id)
                if company is None:
                    return []
                current_targets = resolve_source_targets(company)
                attempts = list(
                    (
                        await session.scalars(
                            select(SourceAttempt)
                            .where(
                                SourceAttempt.company_id == claimed.company_id,
                                SourceAttempt.status == SourceStatus.COMPLETED,
                            )
                            .order_by(
                                SourceAttempt.finished_at.desc().nullslast(),
                                SourceAttempt.id.desc(),
                            )
                        )
                    ).all()
                )

                reused: list[uuid.UUID] = []
                reused_types: set[SourceType] = set()
                for attempt in attempts:
                    if attempt.source_type.value in selected or attempt.source_type in reused_types:
                        continue
                    target = current_targets[attempt.source_type.value.lower()]
                    if not _same_source_target(attempt.request_target, target):
                        continue
                    session.add(
                        JobSourceInput(
                            job_id=claimed.job_id,
                            source_attempt_id=attempt.id,
                            usage=SourceUsage.REUSED,
                            source_type=attempt.source_type,
                        )
                    )
                    reused.append(attempt.id)
                    reused_types.add(attempt.source_type)
                return reused

    # ------------------------------------------------------------------
    # Phase 6 – Completion policy + AI hook
    # ------------------------------------------------------------------

    async def _evaluate_completion(
        self,
        claimed: ClaimedJob,
        *,
        has_completed: bool,
        has_reused: bool,
    ) -> None:
        """Apply the DONE/FAILED completion policy.

        At least 1 COMPLETED source → proceed to AI analysis (T036).
        No COMPLETED source (incl. name-only) → FAILED immediately.

        The AI analysis result determines the final DONE/FAILED job state.
        """
        if not has_completed and claimed.job_type == JobType.SOURCE_RETRY:
            if has_reused and claimed.baseline_assessment_id is not None:
                async with SessionFactory() as session:
                    async with session.begin():
                        await finish_source_retry_no_change(session, job_id=claimed.job_id)
                return
            async with SessionFactory() as session:
                async with session.begin():
                    await finish_job_failed(
                        session,
                        job_id=claimed.job_id,
                        company_id=claimed.company_id,
                        failure_code="NO_RETRY_SOURCE_COMPLETED",
                        failure_detail="No selected retry source completed successfully.",
                    )
            return

        if not has_completed:
            logger.warning(
                "orchestrator_no_completed_source",
                extra={"job_id": str(claimed.job_id)},
            )
            async with SessionFactory() as session:
                async with session.begin():
                    await finish_job_failed(
                        session,
                        job_id=claimed.job_id,
                        company_id=claimed.company_id,
                        failure_code="NO_COMPLETED_SOURCE",
                        failure_detail=(
                            "No source completed successfully. Job cannot proceed to AI analysis."
                        ),
                    )
            return

        # Delegate to AI analysis orchestration (T036).
        # T036 is responsible for creating AnalysisAttempt rows, calling the AI
        # adapter, validating output, promoting the assessment, and calling
        # finish_job_done or finish_job_failed.
        # Delegate to AI analysis orchestration (T036).
        # T036 is responsible for creating AnalysisAttempt rows, calling the AI
        # adapter, validating output, promoting the assessment, and calling
        # finish_job_done or finish_job_failed.
        logger.info(
            "orchestrator_handing_off_to_ai",
            extra={"job_id": str(claimed.job_id), "company_id": str(claimed.company_id)},
        )
        from app.enrichment.analysis import run_ai_analysis

        await run_ai_analysis(claimed)


def _same_source_target(left: str | None, right: str | None) -> bool:
    def normalize(value: str | None) -> str | None:
        return value.strip().rstrip("/").casefold() if value and value.strip() else None

    return normalize(left) == normalize(right)


# ---------------------------------------------------------------------------
# Internal data class
# ---------------------------------------------------------------------------


@dataclass
class _AttemptSpec:
    """Internal record of one source attempt's runtime parameters."""

    attempt_id: uuid.UUID
    source_type: SourceType
    target: str | None
    adapter: Any
    deadline: datetime
    has_target: bool
