import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.adapters.protocols import RecoveryAdapter
from app.enrichment.recovery import run_llm_recovery
from app.models.enums import DataOrigin, SourceType


@pytest.mark.asyncio
async def test_run_llm_recovery_uses_combined_evidence_once(monkeypatch: pytest.MonkeyPatch) -> None:
    company_id = uuid.uuid4()
    company = SimpleNamespace(
        annual_revenue_usd=None,
        total_funding=2500000,
        latest_funding_round=None,
        latest_funding_amount=None,
        last_raised_at=None,
        name="Acme",
        website="https://acme.example",
        linkedin="https://www.linkedin.com/company/acme/",
        facebook=None,
        twitter=None,
        street=None,
        city="Ho Chi Minh City",
        state=None,
        country="Vietnam",
        postcode=None,
        company_phone=None,
        industry="Software Development",
        employee_count=250,
        founded_year=2010,
        sic_codes=None,
        naics_codes=None,
        keywords=[],
        technologies=[],
        parent_company_name=None,
        retail_locations=None,
        additional_fields={},
    )
    website_attempt = SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.WEBSITE,
        raw_snapshot={"source_url": "https://acme.example", "title": "Acme"},
        normalized_snapshot={"name": "Acme", "website": "https://acme.example"},
    )
    linkedin_attempt = SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.LINKEDIN,
        raw_snapshot={"source_url": "https://www.linkedin.com/company/acme/"},
        normalized_snapshot={"industry": "Software Development"},
    )

    adapter = AsyncMock(spec=RecoveryAdapter)
    adapter.recover.return_value = {
        "annual_revenue_usd": 1000000,
        "latest_funding_round": "Series A",
        "employee_count": "200-500",
    }

    session = AsyncMock()
    session.get = AsyncMock(return_value=company)
    captured_statements = []

    async def fake_execute(stmt):
        captured_statements.append(stmt)

    session.execute = AsyncMock(side_effect=fake_execute)

    recorded = []

    async def fake_upsert(session_arg, prov):
        recorded.append(prov)

    monkeypatch.setattr("app.enrichment.recovery._upsert_provenance", fake_upsert)

    await run_llm_recovery(
        session,
        company_id=company_id,
        completed_attempts=[website_attempt, linkedin_attempt],
        adapter=adapter,
    )

    adapter.recover.assert_awaited_once()
    request = adapter.recover.await_args.args[0]
    assert request.company_id == company_id
    assert "annual_revenue_usd" in request.missing_fields
    assert "latest_funding_round" in request.missing_fields
    assert "latest_funding_amount" in request.missing_fields
    assert "last_raised_at" in request.missing_fields
    assert request.mapped_fields["total_funding"] == 2500000
    assert len(request.unmapped_evidence) == 2
    assert "linkedin" in request.recovery_text
    assert request.unmapped_evidence[0]["source_type"] == "WEBSITE"
    assert request.unmapped_evidence[1]["source_type"] == "LINKEDIN"
    assert session.execute.await_count == 1
    assert recorded
    assert all(prov["origin"] == DataOrigin.LLM_RECOVERY for prov in recorded)
    stmt = captured_statements[0]
    compiled_values = {
        getattr(key, "name", str(key)): value for key, value in stmt._values.items()
    }
    assert "employee_count" not in compiled_values
    assert compiled_values["additional_fields"].value["employeeCountFormatted"] == "200-500"
