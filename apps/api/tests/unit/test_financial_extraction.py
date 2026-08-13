import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.enrichment.merge import _build_financial_corpus_text, apply_financial_extraction
from app.models.enums import SourceType
from app.services.financial_extractor import (
    _GEMINI_FINANCIAL_JSON_SCHEMA,
    FinancialExtractionResult,
    normalize_financial_extraction,
)


def test_financial_extraction_uses_provider_compatible_schema() -> None:
    serialized = str(_GEMINI_FINANCIAL_JSON_SCHEMA)

    assert "additionalProperties" not in serialized
    assert "default" not in serialized
    assert set(_GEMINI_FINANCIAL_JSON_SCHEMA["required"]) == set(
        _GEMINI_FINANCIAL_JSON_SCHEMA["properties"]
    )


def test_normalize_financial_extraction_casts_types() -> None:
    result = normalize_financial_extraction(
        {
            "annualRevenueUsd": 123456.78,
            "totalFunding": "2500000",
            "latestFundingRound": "Series A",
            "latestFundingAmount": 750000.0,
            "lastRaisedAt": "2024-05-17",
        }
    )

    assert result == FinancialExtractionResult(
        annual_revenue_usd=Decimal("123456.78"),
        total_funding=Decimal("2500000"),
        latest_funding_round="Series A",
        latest_funding_amount=Decimal("750000.0"),
        last_raised_at=date(2024, 5, 17),
    )


def test_normalize_financial_extraction_rejects_invalid_schema() -> None:
    assert (
        normalize_financial_extraction(
            {
                "annualRevenueUsd": "not-a-number",
                "totalFunding": 2500000,
                "latestFundingRound": "Series A",
                "latestFundingAmount": 750000,
                "lastRaisedAt": "2024-05-17",
            }
        )
        is None
    )


def test_build_financial_corpus_text_uses_website_recovery_text_only() -> None:
    attempts = [
        SimpleNamespace(
            source_type=SourceType.LINKEDIN,
            raw_snapshot={"recovery_text": "LinkedIn should not be used"},
            normalized_snapshot={"description": "Nope"},
        ),
        SimpleNamespace(
            source_type=SourceType.WEBSITE,
            raw_snapshot={"recovery_text": "Annual report says revenue grew.", "noise": None},
            normalized_snapshot={"description": "About page"},
        ),
    ]

    corpus_text = _build_financial_corpus_text(attempts)

    assert "Annual report says revenue grew." in corpus_text
    assert "LinkedIn should not be used" not in corpus_text


@pytest.mark.asyncio
async def test_apply_financial_extraction_updates_company_and_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    company_id = uuid.uuid4()
    attempt_id = uuid.uuid4()
    company = SimpleNamespace(
        id=company_id,
        annual_revenue_usd=None,
        total_funding=None,
        latest_funding_round=None,
        latest_funding_amount=None,
        last_raised_at=None,
        additional_fields={},
    )
    attempt = SimpleNamespace(
        id=attempt_id,
        source_type=SourceType.WEBSITE,
        request_target="https://acme.example",
        finished_at=datetime(2026, 8, 13, tzinfo=UTC),
        raw_snapshot={"recovery_text": "Acme reported $1.5M annual revenue and raised Series A."},
        normalized_snapshot={"description": "Acme builds software."},
    )

    session = AsyncMock()
    session.get = AsyncMock(return_value=company)
    session.execute = AsyncMock()

    captured_provenance: list[dict] = []

    async def fake_upsert(_session, prov):
        captured_provenance.append(prov)

    monkeypatch.setattr(
        "app.enrichment.merge.extract_financial_data",
        AsyncMock(
            return_value=FinancialExtractionResult(
                annual_revenue_usd=Decimal("1500000"),
                total_funding=Decimal("2500000"),
                latest_funding_round="Series A",
                latest_funding_amount=Decimal("2500000"),
                last_raised_at=date(2024, 5, 17),
            )
        ),
    )
    monkeypatch.setattr("app.enrichment.merge._upsert_provenance", fake_upsert)

    updated = await apply_financial_extraction(
        session,
        company_id=company_id,
        completed_attempts=[attempt],
    )

    assert updated is True
    assert session.execute.await_count == 1
    update_stmt = session.execute.await_args.args[0]
    compiled = {getattr(key, "name", str(key)): value for key, value in update_stmt._values.items()}
    assert compiled["annual_revenue_usd"].value == Decimal("1500000")
    assert compiled["latest_funding_round"].value == "Series A"
    assert len(captured_provenance) == 5
    assert all(prov["source_attempt_id"] == attempt_id for prov in captured_provenance)


@pytest.mark.asyncio
async def test_apply_financial_extraction_skips_when_company_already_has_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    company_id = uuid.uuid4()
    company = SimpleNamespace(
        id=company_id,
        annual_revenue_usd=Decimal("1500000"),
        total_funding=None,
        latest_funding_round=None,
        latest_funding_amount=None,
        last_raised_at=None,
        additional_fields={},
    )
    attempt = SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.WEBSITE,
        request_target="https://acme.example",
        finished_at=datetime(2026, 8, 13, tzinfo=UTC),
        raw_snapshot={"recovery_text": "Acme reported $1.5M annual revenue."},
        normalized_snapshot={},
    )

    session = AsyncMock()
    session.get = AsyncMock(return_value=company)
    session.execute = AsyncMock()

    monkeypatch.setattr(
        "app.enrichment.merge.extract_financial_data",
        AsyncMock(
            return_value=FinancialExtractionResult(
                annual_revenue_usd=Decimal("1500000"),
                total_funding=None,
                latest_funding_round=None,
                latest_funding_amount=None,
                last_raised_at=None,
            )
        ),
    )
    monkeypatch.setattr("app.enrichment.merge._upsert_provenance", AsyncMock())

    updated = await apply_financial_extraction(
        session,
        company_id=company_id,
        completed_attempts=[attempt],
    )

    assert updated is False
    assert session.execute.await_count == 0
