"""Unit tests for adapter protocols, data types, and failure taxonomy."""

import uuid
from datetime import datetime, timezone

import pytest

from app.adapters.protocols import (
    RETRYABLE_FAILURE_CODES,
    AiAnalysisAdapter,
    AnalysisRequest,
    CareersAdapter,
    FailureCode,
    LinkedInAdapter,
    NewsAdapter,
    SourceRequest,
    SourceResult,
    WebsiteAdapter,
    failed_result,
    skipped_result,
    succeeded_result,
)
from app.models.enums import SourceType


def _make_request(source_type: SourceType = SourceType.WEBSITE) -> SourceRequest:
    return SourceRequest(
        attempt_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        source_type=source_type,
        target="https://example.com",
        deadline=datetime(2099, 1, 1, tzinfo=timezone.utc),
    )


# ---------------------------------------------------------------------------
# SourceRequest immutability
# ---------------------------------------------------------------------------


def test_source_request_is_immutable() -> None:
    req = _make_request()
    with pytest.raises((AttributeError, TypeError)):
        req.target = "https://other.com"  # type: ignore[misc]


def test_source_request_fields() -> None:
    attempt_id = uuid.uuid4()
    company_id = uuid.uuid4()
    deadline = datetime(2030, 6, 1, tzinfo=timezone.utc)
    req = SourceRequest(
        attempt_id=attempt_id,
        company_id=company_id,
        source_type=SourceType.LINKEDIN,
        target="https://linkedin.com/company/acme",
        deadline=deadline,
    )
    assert req.attempt_id == attempt_id
    assert req.company_id == company_id
    assert req.source_type == SourceType.LINKEDIN
    assert req.target == "https://linkedin.com/company/acme"
    assert req.deadline == deadline


# ---------------------------------------------------------------------------
# SourceResult convenience constructors
# ---------------------------------------------------------------------------


def test_succeeded_result_outcome() -> None:
    now = datetime.now(tz=timezone.utc)
    result = succeeded_result(
        SourceType.WEBSITE,
        candidate_fields={"name": "Acme"},
        evidence={"title": "Acme"},
        observed_at=now,
    )
    assert result.outcome == "SUCCEEDED"
    assert result.failure_code is None
    assert result.candidate_fields == {"name": "Acme"}
    assert result.source_type == SourceType.WEBSITE


def test_failed_result_outcome() -> None:
    now = datetime.now(tz=timezone.utc)
    result = failed_result(
        SourceType.LINKEDIN,
        failure_code=FailureCode.SOURCE_RATE_LIMITED,
        failure_detail="Rate limited.",
        observed_at=now,
        retry_after_seconds=30.0,
    )
    assert result.outcome == "FAILED"
    assert result.failure_code == FailureCode.SOURCE_RATE_LIMITED
    assert result.retry_after_seconds == 30.0
    assert result.candidate_fields == {}


def test_skipped_result_outcome() -> None:
    now = datetime.now(tz=timezone.utc)
    result = skipped_result(
        SourceType.NEWS,
        observed_at=now,
    )
    assert result.outcome == "SKIPPED"
    assert result.failure_code == FailureCode.SOURCE_NO_DATA
    assert result.candidate_fields == {}


# ---------------------------------------------------------------------------
# FailureCode taxonomy
# ---------------------------------------------------------------------------


def test_failure_code_values_match_spec() -> None:
    """All failure codes from source-adapters.md are present."""
    expected = {
        "SOURCE_TIMEOUT",
        "SOURCE_RATE_LIMITED",
        "SOURCE_UNAVAILABLE",
        "SOURCE_AUTH_REQUIRED",
        "SOURCE_BLOCKED",
        "SOURCE_INVALID_INPUT",
        "SOURCE_UNSAFE_TARGET",
        "SOURCE_PARSE_FAILED",
        "SOURCE_NO_DATA",
    }
    actual = {code.value for code in FailureCode}
    assert actual == expected


def test_retryable_codes() -> None:
    assert FailureCode.SOURCE_TIMEOUT in RETRYABLE_FAILURE_CODES
    assert FailureCode.SOURCE_RATE_LIMITED in RETRYABLE_FAILURE_CODES
    assert FailureCode.SOURCE_UNAVAILABLE in RETRYABLE_FAILURE_CODES


def test_non_retryable_codes() -> None:
    non_retryable = {
        FailureCode.SOURCE_AUTH_REQUIRED,
        FailureCode.SOURCE_BLOCKED,
        FailureCode.SOURCE_INVALID_INPUT,
        FailureCode.SOURCE_UNSAFE_TARGET,
        FailureCode.SOURCE_PARSE_FAILED,
        FailureCode.SOURCE_NO_DATA,
    }
    for code in non_retryable:
        assert code not in RETRYABLE_FAILURE_CODES, f"{code} should be non-retryable"


# ---------------------------------------------------------------------------
# Protocol structural subtyping (runtime_checkable)
# ---------------------------------------------------------------------------


class _MinimalWebsite:
    async def collect(self, request: SourceRequest) -> SourceResult: ...  # type: ignore[return]


class _MinimalLinkedIn:
    async def collect(self, request: SourceRequest) -> SourceResult: ...  # type: ignore[return]


class _MinimalCareers:
    async def collect(self, request: SourceRequest) -> SourceResult: ...  # type: ignore[return]


class _MinimalNews:
    async def collect(self, request: SourceRequest) -> SourceResult: ...  # type: ignore[return]


class _MinimalAi:
    async def analyze(self, request: AnalysisRequest) -> dict: ...  # type: ignore[return]


def test_protocol_structural_subtyping() -> None:
    assert isinstance(_MinimalWebsite(), WebsiteAdapter)
    assert isinstance(_MinimalLinkedIn(), LinkedInAdapter)
    assert isinstance(_MinimalCareers(), CareersAdapter)
    assert isinstance(_MinimalNews(), NewsAdapter)
    assert isinstance(_MinimalAi(), AiAnalysisAdapter)


def test_class_missing_method_does_not_satisfy_protocol() -> None:
    class _NoCollect:
        pass

    assert not isinstance(_NoCollect(), WebsiteAdapter)
    assert not isinstance(_NoCollect(), LinkedInAdapter)
