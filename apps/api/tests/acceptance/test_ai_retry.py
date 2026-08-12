import uuid
from datetime import UTC, datetime

from httpx import AsyncClient
from sqlalchemy import func, select

from app.adapters.fakes import FakeAiAnalysisAdapter
from app.enrichment.analysis import claim_next_manual_ai_attempt, run_manual_ai_retry
from app.infrastructure.db import SessionFactory
from app.models.enums import (
    AnalysisStatus,
    AnalysisTrigger,
    EnrichmentStatus,
    SourceStatus,
    SourceType,
    SourceUsage,
)
from app.models.tables import (
    AnalysisAttempt,
    Company,
    EnrichmentJob,
    JobSourceInput,
    OpportunityAssessment,
    SourceAttempt,
)


async def test_manual_ai_retry_reuses_source_snapshot_and_resolves_failed_job(
    authenticated_client: AsyncClient,
    monkeypatch,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Acme Labs", "website": "https://acme.example"},
    )
    assert created.status_code == 201, created.text
    company_id = uuid.UUID(created.json()["company"]["id"])
    job_id = uuid.UUID(created.json()["enrichmentJob"]["id"])

    source_attempt_id = uuid.uuid4()
    async with SessionFactory() as session:
        async with session.begin():
            job = await session.get(EnrichmentJob, job_id)
            company = await session.get(Company, company_id)
            assert job is not None
            assert company is not None
            job.status = EnrichmentStatus.FAILED
            job.failure_code = "AI_VALIDATION_FAILED"
            job.failure_detail = "AI output did not match the contract."
            job.finished_at = datetime.now(tz=UTC)
            company.enrichment_status = EnrichmentStatus.FAILED

            source_attempt = SourceAttempt(
                id=source_attempt_id,
                company_id=company_id,
                owning_job_id=job_id,
                source_type=SourceType.WEBSITE,
                status=SourceStatus.COMPLETED,
                attempt_number=1,
                request_target="https://acme.example",
                normalized_snapshot={
                    "name": "Acme Labs",
                    "website": "https://acme.example",
                },
                finished_at=datetime.now(tz=UTC),
            )
            session.add(source_attempt)
            await session.flush()
            session.add(
                JobSourceInput(
                    job_id=job_id,
                    source_attempt_id=source_attempt_id,
                    usage=SourceUsage.COLLECTED,
                    source_type=SourceType.WEBSITE,
                )
            )
            session.add(
                AnalysisAttempt(
                    job_id=job_id,
                    trigger=AnalysisTrigger.INITIAL,
                    status=AnalysisStatus.FAILED,
                    attempt_number=1,
                    input_snapshot_hash="0" * 64,
                    prompt_version=job.prompt_version,
                    failure_code="AI_VALIDATION_FAILED",
                    failure_detail="AI output did not match the contract.",
                    created_by_user_id=job.created_by_user_id,
                    finished_at=datetime.now(tz=UTC),
                )
            )

    accepted = await authenticated_client.post(
        f"/api/v1/enrichment-jobs/{job_id}/ai-retries"
    )
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["trigger"] == "MANUAL_AI_RETRY"
    assert accepted.json()["status"] == "WAITING"
    assert accepted.json()["attemptNumber"] == 2

    duplicate = await authenticated_client.post(
        f"/api/v1/enrichment-jobs/{job_id}/ai-retries"
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "AI_RETRY_ACTIVE"

    async with SessionFactory() as session:
        async with session.begin():
            claimed = await claim_next_manual_ai_attempt(session)
    assert claimed is not None

    monkeypatch.setattr(
        "app.enrichment.analysis._build_ai_adapter",
        lambda _: FakeAiAnalysisAdapter(),
    )
    await run_manual_ai_retry(claimed)

    async with SessionFactory() as session:
        job = await session.get(EnrichmentJob, job_id)
        company = await session.get(Company, company_id)
        source_count = await session.scalar(
            select(func.count()).select_from(SourceAttempt).where(
                SourceAttempt.owning_job_id == job_id
            )
        )
        assessment_count = await session.scalar(
            select(func.count()).select_from(OpportunityAssessment).where(
                OpportunityAssessment.job_id == job_id
            )
        )
        completed_retry = await session.scalar(
            select(AnalysisAttempt).where(
                AnalysisAttempt.job_id == job_id,
                AnalysisAttempt.trigger == AnalysisTrigger.MANUAL_AI_RETRY,
            )
        )

    assert job is not None
    assert company is not None
    assert completed_retry is not None
    assert job.status == EnrichmentStatus.DONE
    assert company.enrichment_status == EnrichmentStatus.DONE
    assert completed_retry.status == AnalysisStatus.COMPLETED
    assert source_count == 1
    assert assessment_count == 1
    assert company.active_assessment_id == completed_retry.assessment_id
