"""Adapter protocols, shared data types, and failure taxonomy.

All orchestration depends on these contracts, never on provider SDK or browser types.
See: specs/001-company-enrichment-mvp/contracts/source-adapters.md
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable

from app.models.enums import SourceType

# ---------------------------------------------------------------------------
# Failure taxonomy (source-adapters.md §Failure taxonomy)
# ---------------------------------------------------------------------------


class FailureCode(StrEnum):
    """Canonical failure codes for all source adapters."""

    SOURCE_TIMEOUT = "SOURCE_TIMEOUT"
    """Bounded deadline expired. Retryable."""

    SOURCE_RATE_LIMITED = "SOURCE_RATE_LIMITED"
    """Provider requested backoff; valid Retry-After honored. Retryable."""

    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"
    """Transient network or 5xx failure. Retryable."""

    SOURCE_AUTH_REQUIRED = "SOURCE_AUTH_REQUIRED"
    """Credential absent, expired, or rejected. Non-retryable."""

    SOURCE_BLOCKED = "SOURCE_BLOCKED"
    """Provider denied or blocked access. Non-retryable."""

    SOURCE_INVALID_INPUT = "SOURCE_INVALID_INPUT"
    """Missing or unsupported identifier. Non-retryable."""

    SOURCE_UNSAFE_TARGET = "SOURCE_UNSAFE_TARGET"
    """SSRF or redirect rejection. Non-retryable."""

    SOURCE_PARSE_FAILED = "SOURCE_PARSE_FAILED"
    """Response could not be normalized. Non-retryable."""

    SOURCE_NO_DATA = "SOURCE_NO_DATA"
    """Reachable but no useful new data. Non-retryable."""


#: Failure codes that are safe to retry automatically.
RETRYABLE_FAILURE_CODES: frozenset[FailureCode] = frozenset(
    {
        FailureCode.SOURCE_TIMEOUT,
        FailureCode.SOURCE_RATE_LIMITED,
        FailureCode.SOURCE_UNAVAILABLE,
    }
)


# ---------------------------------------------------------------------------
# Shared request / result types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceRequest:
    """Immutable input to any source adapter's collect() call.

    ``target`` is the one validated public URL relevant to this adapter.
    SSRF validation must have passed before construction.
    ``deadline`` is a timezone-aware UTC datetime; adapters must not
    exceed it even across internal retries.
    """

    attempt_id: uuid.UUID
    company_id: uuid.UUID
    source_type: SourceType
    target: str
    deadline: datetime


@dataclass(frozen=True)
class SourceResult:
    """Immutable output from any source adapter's collect() call.

    ``outcome`` maps to SourceStatus as follows:
      - SUCCEEDED → COMPLETED
      - FAILED    → FAILED
      - SKIPPED   → SKIPPED

    ``candidate_fields`` holds normalized company fields extracted from the
    provider response. ``evidence`` holds sanitized supporting material
    (no raw HTML, no credentials, no cookies).
    ``failure_code`` and ``failure_detail`` are only set when outcome is FAILED.
    ``retry_after_seconds`` is a hint for the orchestrator when
    outcome is FAILED and failure_code is SOURCE_RATE_LIMITED.
    """

    source_type: SourceType
    outcome: Literal["SUCCEEDED", "FAILED", "SKIPPED"]
    candidate_fields: dict[str, Any]
    evidence: dict[str, Any]
    observed_at: datetime
    failure_code: FailureCode | None = None
    failure_detail: str | None = None
    retry_after_seconds: float | None = None


def succeeded_result(
    source_type: SourceType,
    *,
    candidate_fields: dict[str, Any],
    evidence: dict[str, Any],
    observed_at: datetime,
) -> SourceResult:
    """Convenience constructor for a successful adapter result."""
    return SourceResult(
        source_type=source_type,
        outcome="SUCCEEDED",
        candidate_fields=candidate_fields,
        evidence=evidence,
        observed_at=observed_at,
    )


def failed_result(
    source_type: SourceType,
    *,
    failure_code: FailureCode,
    failure_detail: str,
    observed_at: datetime,
    retry_after_seconds: float | None = None,
) -> SourceResult:
    """Convenience constructor for a failed adapter result."""
    return SourceResult(
        source_type=source_type,
        outcome="FAILED",
        candidate_fields={},
        evidence={},
        observed_at=observed_at,
        failure_code=failure_code,
        failure_detail=failure_detail,
        retry_after_seconds=retry_after_seconds,
    )


def skipped_result(
    source_type: SourceType,
    *,
    failure_code: FailureCode = FailureCode.SOURCE_NO_DATA,
    failure_detail: str = "No useful data found.",
    observed_at: datetime,
) -> SourceResult:
    """Convenience constructor for a skipped (no-data) adapter result."""
    return SourceResult(
        source_type=source_type,
        outcome="SKIPPED",
        candidate_fields={},
        evidence={},
        observed_at=observed_at,
        failure_code=failure_code,
        failure_detail=failure_detail,
    )


# ---------------------------------------------------------------------------
# AI Analysis request / result types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnalysisRequest:
    """Input to the AI analysis adapter.

    ``prompt_snapshot`` is the immutable prompt text captured at job creation.
    ``source_snapshots`` contains only successful source attempt snapshots;
    failed attempts, cookies, keys, tokens, and authorization headers are
    excluded before this object is constructed.
    """

    attempt_id: uuid.UUID
    job_id: uuid.UUID
    company_id: uuid.UUID
    prompt_snapshot: str
    prompt_version: int
    source_snapshots: list[dict[str, Any]] = field(default_factory=list)
    validation_feedback: list[dict[str, str]] = field(default_factory=list)
    deadline: datetime | None = None


class AiProviderRequestError(RuntimeError):
    """Sanitized provider failure with retry metadata for the AI orchestrator."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retryable: bool = False,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.retry_after_seconds = retry_after_seconds


# ---------------------------------------------------------------------------
# Adapter protocols (structural subtyping via Protocol)
# ---------------------------------------------------------------------------


@runtime_checkable
class WebsiteAdapter(Protocol):
    """Adapter for crawling a company website."""

    async def collect(self, request: SourceRequest) -> SourceResult: ...


@runtime_checkable
class LinkedInAdapter(Protocol):
    """Adapter for collecting LinkedIn company data."""

    async def collect(self, request: SourceRequest) -> SourceResult: ...


@runtime_checkable
class CareersAdapter(Protocol):
    """Adapter for collecting careers / hiring signal data."""

    async def collect(self, request: SourceRequest) -> SourceResult: ...


@runtime_checkable
class NewsAdapter(Protocol):
    """Adapter for collecting news / business-signal data."""

    async def collect(self, request: SourceRequest) -> SourceResult: ...


@runtime_checkable
class AiAnalysisAdapter(Protocol):
    """Adapter for AI-driven opportunity analysis.

    Returns the raw validated JSON dict; the orchestrator is responsible
    for schema validation against opportunity-analysis.schema.json before
    persisting an OpportunityAssessment.
    """

    async def analyze(self, request: AnalysisRequest) -> dict[str, Any]: ...


@dataclass(frozen=True)
class RecoveryRequest:
    """Input to the LLM Recovery adapter."""

    company_id: uuid.UUID
    missing_fields: list[str]
    mapped_fields: dict[str, Any]
    unmapped_evidence: list[dict[str, Any]]
    recovery_text: str


@runtime_checkable
class RecoveryAdapter(Protocol):
    """Adapter for recovering and validating canonical fields using LLM."""

    async def recover(self, request: RecoveryRequest) -> dict[str, Any]: ...
