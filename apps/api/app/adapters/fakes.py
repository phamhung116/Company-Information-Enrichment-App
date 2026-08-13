"""Deterministic fake adapters for unit and acceptance testing.

Default automated tests make no live calls. Import the fake you need
from this module and inject it in place of the real adapter.

See: specs/001-company-enrichment-mvp/contracts/source-adapters.md §Test doubles
"""

from datetime import UTC, datetime
from typing import Any

from app.adapters.protocols import (
    AnalysisRequest,
    FailureCode,
    SourceRequest,
    SourceResult,
    failed_result,
    skipped_result,
    succeeded_result,
)
from app.models.enums import SourceType


def _now() -> datetime:
    return datetime.now(tz=UTC)


# ---------------------------------------------------------------------------
# Website fake adapters
# ---------------------------------------------------------------------------


class FakeWebsiteAdapter:
    """Returns a deterministic successful website crawl result."""

    CANDIDATE_FIELDS: dict[str, Any] = {
        "name": "Acme Corporation",
        "website": "https://www.acme-example.com",
        "description": "Acme builds enterprise software solutions.",
        "keywords": ["enterprise", "software", "cloud"],
        "industry": "Software",
    }

    async def collect(self, request: SourceRequest) -> SourceResult:
        return succeeded_result(
            SourceType.WEBSITE,
            candidate_fields=dict(self.CANDIDATE_FIELDS),
            evidence={
                "title": "Acme Corporation – Enterprise Software",
                "meta_description": "Acme builds enterprise software solutions.",
                "og_site_name": "Acme Corporation",
                "source_url": request.target,
            },
            observed_at=_now(),
        )


class FakeWebsiteTimeoutAdapter:
    """Simulates a website crawl that times out."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return failed_result(
            SourceType.WEBSITE,
            failure_code=FailureCode.SOURCE_TIMEOUT,
            failure_detail="HTTP request exceeded deadline.",
            observed_at=_now(),
        )


class FakeWebsiteNoDataAdapter:
    """Simulates a reachable website that yields no useful data."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return skipped_result(
            SourceType.WEBSITE,
            failure_code=FailureCode.SOURCE_NO_DATA,
            failure_detail="Page returned no extractable company fields.",
            observed_at=_now(),
        )


class FakeWebsiteUnavailableAdapter:
    """Simulates a transient network failure for the website adapter."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return failed_result(
            SourceType.WEBSITE,
            failure_code=FailureCode.SOURCE_UNAVAILABLE,
            failure_detail="Connection refused.",
            observed_at=_now(),
        )


class FakeWebsiteUnsafeTargetAdapter:
    """Simulates SSRF rejection for a private/loopback target."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return failed_result(
            SourceType.WEBSITE,
            failure_code=FailureCode.SOURCE_UNSAFE_TARGET,
            failure_detail="Target resolves to a private network address.",
            observed_at=_now(),
        )


# ---------------------------------------------------------------------------
# LinkedIn fake adapters
# ---------------------------------------------------------------------------


class FakeLinkedInAdapter:
    """Returns a deterministic successful LinkedIn company result."""

    CANDIDATE_FIELDS: dict[str, Any] = {
        "name": "Acme Corporation",
        "linkedin": "https://linkedin.com/company/acme",
        "description": "Acme builds enterprise software for global clients.",
        "industry": "Software Development",
        "employee_count": 250,
        "founded_year": 2010,
        "website": "https://www.acme-example.com",
        "city": "Ho Chi Minh City",
        "country": "Vietnam",
    }

    async def collect(self, request: SourceRequest) -> SourceResult:
        return succeeded_result(
            SourceType.LINKEDIN,
            candidate_fields=dict(self.CANDIDATE_FIELDS),
            evidence={
                "follower_count": 1200,
                "source_url": request.target,
            },
            observed_at=_now(),
        )


class FakeLinkedInRateLimitAdapter:
    """Simulates LinkedIn rate limiting (HTTP 429) exhausting all retries."""

    def __init__(self, retry_after_seconds: float = 30.0) -> None:
        self._retry_after = retry_after_seconds

    async def collect(self, request: SourceRequest) -> SourceResult:
        return failed_result(
            SourceType.LINKEDIN,
            failure_code=FailureCode.SOURCE_RATE_LIMITED,
            failure_detail="Provider returned HTTP 429; retry after exhausted.",
            observed_at=_now(),
            retry_after_seconds=self._retry_after,
        )


class FakeLinkedInBlockedAdapter:
    """Simulates LinkedIn blocking access (non-retryable)."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return failed_result(
            SourceType.LINKEDIN,
            failure_code=FailureCode.SOURCE_BLOCKED,
            failure_detail="Provider denied access.",
            observed_at=_now(),
        )


class FakeLinkedInAuthRequiredAdapter:
    """Simulates missing or rejected LinkedIn credentials."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return failed_result(
            SourceType.LINKEDIN,
            failure_code=FailureCode.SOURCE_AUTH_REQUIRED,
            failure_detail="Apify API token absent or rejected.",
            observed_at=_now(),
        )


# ---------------------------------------------------------------------------
# Careers fake adapters
# ---------------------------------------------------------------------------


class FakeCareersAdapter:
    """Returns a deterministic successful careers/hiring-signal result."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return succeeded_result(
            SourceType.CAREERS,
            candidate_fields={},
            evidence={
                "open_roles_count": 12,
                "roles_sample": ["Senior Software Engineer", "Product Manager"],
                "source_url": request.target,
            },
            observed_at=_now(),
        )


class FakeCareersNoDataAdapter:
    """Simulates a careers page with no open roles."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return skipped_result(
            SourceType.CAREERS,
            failure_code=FailureCode.SOURCE_NO_DATA,
            failure_detail="No open roles found on careers page.",
            observed_at=_now(),
        )


# ---------------------------------------------------------------------------
# News fake adapters
# ---------------------------------------------------------------------------


class FakeNewsAdapter:
    """Returns a deterministic successful news/business-signal result."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return succeeded_result(
            SourceType.NEWS,
            candidate_fields={},
            evidence={
                "articles_count": 3,
                "articles_sample": [
                    {"title": "Acme raises Series B", "url": "https://news.example.com/1"},
                    {"title": "Acme expands to APAC", "url": "https://news.example.com/2"},
                ],
                "source_query": request.target,
            },
            observed_at=_now(),
        )


class FakeNewsNoDataAdapter:
    """Simulates a news query that returns no business-signal articles."""

    async def collect(self, request: SourceRequest) -> SourceResult:
        return skipped_result(
            SourceType.NEWS,
            failure_code=FailureCode.SOURCE_NO_DATA,
            failure_detail="No relevant news articles found.",
            observed_at=_now(),
        )


# ---------------------------------------------------------------------------
# AI Analysis fake adapters
# ---------------------------------------------------------------------------

_VALID_AI_OUTPUT: dict[str, Any] = {
    "fitScore": 72,
    "opportunityTypes": ["STAFF_AUG", "PROJECT_BASED"],
    "budgetSignal": "MEDIUM",
    "companyStage": "Growth",
    "techStack": ["Python", "React", "PostgreSQL"],
    "bantTimeline": "Q3 2026",
    "budgetEvidence": "Series B raised; active hiring of engineers.",
    "fitNote": "Strong alignment with staff augmentation services.",
    "callBrief": "Focus on cost efficiency and time-to-hire.",
    "background": {
        "summary": "Acme is a fast-growing SaaS company targeting enterprise clients.",
        "overview": "Founded 2010; 250 employees; Ho Chi Minh City HQ.",
        "businessModel": "B2B SaaS with enterprise contracts.",
        "marketGrowth": "Cloud adoption driving 20% YoY growth.",
        "techTeam": "50+ engineers; polyglot stack.",
        "techLandscape": "AWS-first; Kubernetes; CI/CD mature.",
        "painPoints": "Scaling engineering team rapidly.",
        "roadmap": "Expand APAC presence; launch mobile SDK.",
    },
}


def _fake_field_evidence(request: AnalysisRequest) -> list[dict[str, Any]]:
    evidence_ref = next(
        (
            snapshot.get("evidence_ref")
            for snapshot in request.source_snapshots
            if snapshot.get("evidence_ref")
        ),
        None,
    )
    evidence_refs = [evidence_ref] if evidence_ref else []
    status = "INFERRED" if evidence_ref else "UNKNOWN"
    confidence = 0.8 if evidence_ref else 0
    paths = [
        "fitScore",
        "opportunityTypes",
        "budgetSignal",
        "companyStage",
        "techStack",
        "bantTimeline",
        "budgetEvidence",
        "fitNote",
        "callBrief",
        "background.summary",
        "background.overview",
        "background.businessModel",
        "background.marketGrowth",
        "background.techTeam",
        "background.techLandscape",
        "background.painPoints",
        "background.roadmap",
    ]
    return [
        {
            "fieldPath": path,
            "evidenceStatus": status,
            "confidence": confidence,
            "reason": "Deterministic fake assessment for automated testing.",
            "evidenceRefs": evidence_refs,
        }
        for path in paths
    ]


def _fake_contact_approaches(request: AnalysisRequest) -> list[dict[str, Any]]:
    return [
        {
            "contactId": contact["contactId"],
            "approach": (
                f"Tiếp cận {contact['name']} theo vai trò "
                f"{contact.get('decisionMakingRole') or contact.get('title') or 'hiện có'}; "
                "xác nhận ưu tiên trước khi đề xuất bước tiếp theo."
            ),
            "evidenceRefs": [contact["evidenceRef"]],
        }
        for snapshot in request.source_snapshots
        for contact in snapshot.get("contact_candidates", [])
    ]


class FakeAiAnalysisAdapter:
    """Returns a valid, deterministic AI analysis output dict."""

    async def analyze(self, request: AnalysisRequest) -> dict[str, Any]:
        return {
            **_VALID_AI_OUTPUT,
            "contactApproaches": _fake_contact_approaches(request),
            "fieldEvidence": _fake_field_evidence(request),
        }


class FakeAiMalformedAdapter:
    """Returns a malformed AI output to test validation/retry logic."""

    async def analyze(self, request: AnalysisRequest) -> dict[str, Any]:
        # Missing required fields; invalid budgetSignal; duplicate opportunity.
        return {
            "fitScore": "not-a-number",  # wrong type
            "opportunityTypes": ["STAFF_AUG", "STAFF_AUG"],  # duplicate
            "budgetSignal": "UNSUPPORTED",
        }


class FakeAiEmptyOpportunitiesAdapter:
    """Returns valid AI output with an empty opportunity types list.

    Per spec: opportunityTypes: [] is valid and does not trigger retry.
    """

    async def analyze(self, request: AnalysisRequest) -> dict[str, Any]:
        return {
            **_VALID_AI_OUTPUT,
            "opportunityTypes": [],
            "contactApproaches": _fake_contact_approaches(request),
            "fieldEvidence": _fake_field_evidence(request),
        }


class FakeAiTimeoutAdapter:
    """Simulates an AI analysis that times out (raises RuntimeError)."""

    async def analyze(self, request: AnalysisRequest) -> dict[str, Any]:
        raise RuntimeError("AI analysis deadline exceeded.")
