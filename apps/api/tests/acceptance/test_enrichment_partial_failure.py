import uuid

from httpx import AsyncClient
from sqlalchemy import select

from app.adapters.fakes import (
    FakeAiAnalysisAdapter,
    FakeCareersAdapter,
    FakeCareersNoDataAdapter,
    FakeLinkedInBlockedAdapter,
    FakeNewsNoDataAdapter,
    FakeWebsiteAdapter,
)
from app.enrichment.orchestrator import AdapterSet, InitialJobOrchestrator
from app.enrichment.queue import claim_next_job
from app.infrastructure.db import SessionFactory
from app.models.enums import EnrichmentStatus, SourceStatus, SourceType, SourceUsage
from app.models.tables import Company, EnrichmentJob, JobSourceInput, SourceAttempt


async def test_enrichment_retains_success_when_another_source_fails(
    authenticated_client: AsyncClient,
    monkeypatch,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={
            "name": "Partial Source Labs",
            "website": "https://partial.example",
            "linkedin": "https://linkedin.com/company/partial-source-labs",
        },
    )
    company_id = uuid.UUID(created.json()["company"]["id"])

    monkeypatch.setattr(
        "app.enrichment.analysis._build_ai_adapter",
        lambda _: FakeAiAnalysisAdapter(),
    )
    async with SessionFactory() as session:
        async with session.begin():
            claimed = await claim_next_job(session)
    assert claimed is not None

    orchestrator = InitialJobOrchestrator(
        adapters=AdapterSet(
            website=FakeWebsiteAdapter(),
            linkedin=FakeLinkedInBlockedAdapter(),
            careers=FakeCareersNoDataAdapter(),
            news=FakeNewsNoDataAdapter(),
        )
    )
    await orchestrator.run(claimed)

    async with SessionFactory() as session:
        company = await session.get(Company, company_id)
        job = await session.get(EnrichmentJob, claimed.job_id)
        attempts = list(
            (
                await session.scalars(
                    select(SourceAttempt).where(SourceAttempt.owning_job_id == claimed.job_id)
                )
            ).all()
        )

    assert company is not None and job is not None
    assert company.industry == "Software"
    assert company.enrichment_status == EnrichmentStatus.DONE
    assert job.status == EnrichmentStatus.DONE
    statuses = {attempt.source_type: attempt.status for attempt in attempts}
    assert statuses == {
        SourceType.WEBSITE: SourceStatus.COMPLETED,
        SourceType.LINKEDIN: SourceStatus.FAILED,
        SourceType.CAREERS: SourceStatus.SKIPPED,
        SourceType.NEWS: SourceStatus.SKIPPED,
    }

    unchanged = await authenticated_client.post(
        f"/api/v1/enrichment-jobs/{claimed.job_id}/source-retries",
        json={"sources": ["WEBSITE"]},
    )
    assert unchanged.status_code == 409
    assert unchanged.json()["code"] == "SOURCE_RETRY_NOT_ELIGIBLE"

    retried = await authenticated_client.post(
        f"/api/v1/enrichment-jobs/{claimed.job_id}/source-retries",
        json={"sources": ["LINKEDIN"]},
    )
    assert retried.status_code == 202, retried.text
    assert retried.json()["status"] == "PENDING"
    assert retried.json()["jobType"] == "SOURCE_RETRY"
    assert retried.json()["selectedRetrySources"] == ["LINKEDIN"]

    async with SessionFactory() as session:
        async with session.begin():
            retry_claimed = await claim_next_job(session)
    assert retry_claimed is not None

    await InitialJobOrchestrator(
        adapters=AdapterSet(
            website=None,
            linkedin=FakeLinkedInBlockedAdapter(),
            careers=None,
            news=None,
        )
    ).run(retry_claimed)

    async with SessionFactory() as session:
        retry_job = await session.get(EnrichmentJob, retry_claimed.job_id)
        retry_attempts = list(
            (
                await session.scalars(
                    select(SourceAttempt).where(
                        SourceAttempt.owning_job_id == retry_claimed.job_id
                    )
                )
            ).all()
        )
        retry_inputs = list(
            (
                await session.execute(
                    select(JobSourceInput.source_type, JobSourceInput.usage).where(
                        JobSourceInput.job_id == retry_claimed.job_id
                    )
                )
            ).all()
        )

    assert retry_job is not None
    assert retry_job.status == EnrichmentStatus.DONE
    assert retry_job.retry_outcome is not None
    assert [(attempt.source_type, attempt.status) for attempt in retry_attempts] == [
        (SourceType.LINKEDIN, SourceStatus.FAILED)
    ]
    assert set(retry_inputs) == {
        (SourceType.WEBSITE, SourceUsage.REUSED),
        (SourceType.LINKEDIN, SourceUsage.RETRIED),
    }


async def test_source_retry_fetches_changed_source_and_reuses_unchanged_success(
    authenticated_client: AsyncClient,
    monkeypatch,
) -> None:
    created = await authenticated_client.post(
        "/api/v1/companies",
        json={"name": "Changed Source Labs", "website": "https://changed.example"},
    )
    company_id = uuid.UUID(created.json()["company"]["id"])
    monkeypatch.setattr(
        "app.enrichment.analysis._build_ai_adapter",
        lambda _: FakeAiAnalysisAdapter(),
    )

    async with SessionFactory() as session:
        async with session.begin():
            initial = await claim_next_job(session)
    assert initial is not None
    await InitialJobOrchestrator(
        adapters=AdapterSet(
            website=FakeWebsiteAdapter(),
            careers=FakeCareersNoDataAdapter(),
            news=FakeNewsNoDataAdapter(),
        )
    ).run(initial)

    updated = await authenticated_client.patch(
        f"/api/v1/companies/{company_id}",
        json={"sourceTargets": {"careers": "https://changed.example/jobs"}},
    )
    assert updated.status_code == 200, updated.text
    accepted = await authenticated_client.post(
        f"/api/v1/enrichment-jobs/{initial.job_id}/source-retries",
        json={"sources": ["CAREERS"]},
    )
    assert accepted.status_code == 202, accepted.text

    async with SessionFactory() as session:
        async with session.begin():
            retry = await claim_next_job(session)
    assert retry is not None
    await InitialJobOrchestrator(
        adapters=AdapterSet(
            website=None,
            careers=FakeCareersAdapter(),
            news=None,
        )
    ).run(retry)

    async with SessionFactory() as session:
        retry_job = await session.get(EnrichmentJob, retry.job_id)
        attempts = list(
            (
                await session.scalars(
                    select(SourceAttempt).where(SourceAttempt.owning_job_id == retry.job_id)
                )
            ).all()
        )
        inputs = set(
            (
                await session.execute(
                    select(JobSourceInput.source_type, JobSourceInput.usage).where(
                        JobSourceInput.job_id == retry.job_id
                    )
                )
            ).all()
        )

    assert retry_job is not None and retry_job.status == EnrichmentStatus.DONE
    assert [(attempt.source_type, attempt.status) for attempt in attempts] == [
        (SourceType.CAREERS, SourceStatus.COMPLETED)
    ]
    assert inputs == {
        (SourceType.WEBSITE, SourceUsage.REUSED),
        (SourceType.CAREERS, SourceUsage.RETRIED),
    }
