"""Unit tests for deterministic fake adapters."""

import uuid
from datetime import UTC, datetime

import pytest

from app.adapters.fakes import (
    FakeAiAnalysisAdapter,
    FakeAiEmptyOpportunitiesAdapter,
    FakeAiMalformedAdapter,
    FakeCareersAdapter,
    FakeCareersNoDataAdapter,
    FakeLinkedInAdapter,
    FakeLinkedInAuthRequiredAdapter,
    FakeLinkedInBlockedAdapter,
    FakeLinkedInRateLimitAdapter,
    FakeNewsAdapter,
    FakeNewsNoDataAdapter,
    FakeWebsiteAdapter,
    FakeWebsiteNoDataAdapter,
    FakeWebsiteTimeoutAdapter,
    FakeWebsiteUnavailableAdapter,
    FakeWebsiteUnsafeTargetAdapter,
)
from app.adapters.protocols import (
    AiAnalysisAdapter,
    AnalysisRequest,
    CareersAdapter,
    FailureCode,
    LinkedInAdapter,
    NewsAdapter,
    SourceRequest,
    WebsiteAdapter,
)
from app.models.enums import SourceType


def _make_request(source_type: SourceType = SourceType.WEBSITE) -> SourceRequest:
    return SourceRequest(
        attempt_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        source_type=source_type,
        target="https://www.acme-example.com",
        deadline=datetime(2099, 1, 1, tzinfo=UTC),
    )


def _make_analysis_request() -> AnalysisRequest:
    return AnalysisRequest(
        attempt_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        prompt_snapshot="Analyze this company.",
        prompt_version=1,
        source_snapshots=[{"evidence_ref": "source-attempt:fake"}],
    )


# ---------------------------------------------------------------------------
# Protocol satisfaction
# ---------------------------------------------------------------------------


def test_fake_website_satisfies_protocol() -> None:
    assert isinstance(FakeWebsiteAdapter(), WebsiteAdapter)


def test_fake_linkedin_satisfies_protocol() -> None:
    assert isinstance(FakeLinkedInAdapter(), LinkedInAdapter)


def test_fake_careers_satisfies_protocol() -> None:
    assert isinstance(FakeCareersAdapter(), CareersAdapter)


def test_fake_news_satisfies_protocol() -> None:
    assert isinstance(FakeNewsAdapter(), NewsAdapter)


def test_fake_ai_satisfies_protocol() -> None:
    assert isinstance(FakeAiAnalysisAdapter(), AiAnalysisAdapter)


# ---------------------------------------------------------------------------
# Website fakes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fake_website_returns_succeeded() -> None:
    result = await FakeWebsiteAdapter().collect(_make_request(SourceType.WEBSITE))
    assert result.outcome == "SUCCEEDED"
    assert result.source_type == SourceType.WEBSITE
    assert "name" in result.candidate_fields
    assert "website" in result.candidate_fields
    assert result.failure_code is None


@pytest.mark.asyncio
async def test_fake_website_is_deterministic() -> None:
    adapter = FakeWebsiteAdapter()
    req = _make_request(SourceType.WEBSITE)
    r1 = await adapter.collect(req)
    r2 = await adapter.collect(req)
    assert r1.candidate_fields == r2.candidate_fields


@pytest.mark.asyncio
async def test_fake_website_timeout_returns_failed() -> None:
    result = await FakeWebsiteTimeoutAdapter().collect(_make_request())
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_TIMEOUT


@pytest.mark.asyncio
async def test_fake_website_no_data_returns_skipped() -> None:
    result = await FakeWebsiteNoDataAdapter().collect(_make_request())
    assert result.outcome == "SKIPPED"
    assert result.failure_code == FailureCode.SOURCE_NO_DATA


@pytest.mark.asyncio
async def test_fake_website_unavailable_returns_failed() -> None:
    result = await FakeWebsiteUnavailableAdapter().collect(_make_request())
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_UNAVAILABLE


@pytest.mark.asyncio
async def test_fake_website_unsafe_target_returns_failed() -> None:
    result = await FakeWebsiteUnsafeTargetAdapter().collect(_make_request())
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_UNSAFE_TARGET


# ---------------------------------------------------------------------------
# LinkedIn fakes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fake_linkedin_returns_succeeded() -> None:
    req = _make_request(SourceType.LINKEDIN)
    result = await FakeLinkedInAdapter().collect(req)
    assert result.outcome == "SUCCEEDED"
    assert result.source_type == SourceType.LINKEDIN
    assert "linkedin" in result.candidate_fields
    assert "employee_count" in result.candidate_fields


@pytest.mark.asyncio
async def test_fake_linkedin_rate_limit_returns_failed_with_retry_after() -> None:
    adapter = FakeLinkedInRateLimitAdapter(retry_after_seconds=45.0)
    result = await adapter.collect(_make_request(SourceType.LINKEDIN))
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_RATE_LIMITED
    assert result.retry_after_seconds == 45.0


@pytest.mark.asyncio
async def test_fake_linkedin_blocked_returns_failed() -> None:
    result = await FakeLinkedInBlockedAdapter().collect(_make_request(SourceType.LINKEDIN))
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_BLOCKED


@pytest.mark.asyncio
async def test_fake_linkedin_auth_required_returns_failed() -> None:
    result = await FakeLinkedInAuthRequiredAdapter().collect(_make_request(SourceType.LINKEDIN))
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_AUTH_REQUIRED


# ---------------------------------------------------------------------------
# Careers fakes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fake_careers_returns_succeeded() -> None:
    req = _make_request(SourceType.CAREERS)
    result = await FakeCareersAdapter().collect(req)
    assert result.outcome == "SUCCEEDED"
    assert "open_roles_count" in result.evidence


@pytest.mark.asyncio
async def test_fake_careers_no_data_returns_skipped() -> None:
    result = await FakeCareersNoDataAdapter().collect(_make_request(SourceType.CAREERS))
    assert result.outcome == "SKIPPED"
    assert result.failure_code == FailureCode.SOURCE_NO_DATA


# ---------------------------------------------------------------------------
# News fakes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fake_news_returns_succeeded() -> None:
    req = _make_request(SourceType.NEWS)
    result = await FakeNewsAdapter().collect(req)
    assert result.outcome == "SUCCEEDED"
    assert "articles_count" in result.evidence


@pytest.mark.asyncio
async def test_fake_news_no_data_returns_skipped() -> None:
    result = await FakeNewsNoDataAdapter().collect(_make_request(SourceType.NEWS))
    assert result.outcome == "SKIPPED"


# ---------------------------------------------------------------------------
# AI fakes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fake_ai_returns_valid_dict() -> None:
    req = _make_analysis_request()
    result = await FakeAiAnalysisAdapter().analyze(req)
    assert isinstance(result, dict)
    assert "fitScore" in result
    assert "opportunityTypes" in result
    assert "budgetSignal" in result
    assert result["budgetSignal"] in {"HIGH", "MEDIUM", "LOW", "UNKNOWN"}
    assert result["fieldEvidence"]


@pytest.mark.asyncio
async def test_fake_ai_malformed_returns_invalid_data() -> None:
    req = _make_analysis_request()
    result = await FakeAiMalformedAdapter().analyze(req)
    # fitScore is wrong type, budgetSignal is unsupported, opportunityTypes has duplicate
    assert result["budgetSignal"] == "UNSUPPORTED"
    assert len(result["opportunityTypes"]) != len(set(result["opportunityTypes"]))


@pytest.mark.asyncio
async def test_fake_ai_empty_opportunities_is_valid() -> None:
    req = _make_analysis_request()
    result = await FakeAiEmptyOpportunitiesAdapter().analyze(req)
    assert result["opportunityTypes"] == []
    # fitScore and budgetSignal must still be valid
    assert isinstance(result["fitScore"], int)
    assert result["budgetSignal"] in {"HIGH", "MEDIUM", "LOW"}


@pytest.mark.asyncio
async def test_fake_ai_timeout_raises() -> None:
    req = _make_analysis_request()
    with pytest.raises(RuntimeError, match="deadline"):
        await FakeAiTimeoutAdapter().analyze(req)


# Import FakeAiTimeoutAdapter (it was not included in the fakes imports above)
from app.adapters.fakes import FakeAiTimeoutAdapter  # noqa: E402
