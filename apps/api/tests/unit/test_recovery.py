import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.adapters.gemini import _GEMINI_RECOVERY_JSON_SCHEMA
from app.adapters.protocols import RecoveryAdapter
from app.enrichment.recovery import run_llm_recovery
from app.models.enums import DataOrigin, SourceType


def test_gemini_recovery_uses_provider_compatible_schema() -> None:
    serialized = str(_GEMINI_RECOVERY_JSON_SCHEMA)

    assert "additionalProperties" not in serialized
    assert "default" not in serialized
    assert _GEMINI_RECOVERY_JSON_SCHEMA["properties"]["retail_locations"] == {
        "type": ["integer", "null"]
    }
    assert _GEMINI_RECOVERY_JSON_SCHEMA["properties"]["employee_count"] == {
        "type": ["integer", "string", "null"]
    }


@pytest.mark.asyncio
async def test_run_llm_recovery_uses_combined_evidence_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    compiled_values = {getattr(key, "name", str(key)): value for key, value in stmt._values.items()}
    assert "employee_count" not in compiled_values
    assert compiled_values["additional_fields"].value["employeeCountFormatted"] == "200-500"


@pytest.mark.asyncio
async def test_run_llm_recovery_failure_does_not_write_or_raise() -> None:
    company_id = uuid.uuid4()
    company = SimpleNamespace(
        **{
            field: None
            for field in (
                "annual_revenue_usd",
                "total_funding",
                "latest_funding_round",
                "latest_funding_amount",
                "last_raised_at",
                "website",
                "linkedin",
                "facebook",
                "twitter",
                "street",
                "city",
                "state",
                "country",
                "postcode",
                "company_phone",
                "industry",
                "employee_count",
                "founded_year",
                "sic_codes",
                "naics_codes",
                "keywords",
                "technologies",
                "parent_company_name",
                "retail_locations",
            )
        },
        name="Acme",
        additional_fields={},
    )
    attempt = SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.WEBSITE,
        raw_snapshot={"source_url": "https://acme.example"},
        normalized_snapshot={"name": "Acme"},
    )
    adapter = AsyncMock(spec=RecoveryAdapter)
    adapter.recover.side_effect = RuntimeError("provider unavailable")
    session = AsyncMock()
    session.get = AsyncMock(return_value=company)

    await run_llm_recovery(
        session,
        company_id=company_id,
        completed_attempts=[attempt],
        adapter=adapter,
    )

    adapter.recover.assert_awaited_once()
    session.execute.assert_not_awaited()
