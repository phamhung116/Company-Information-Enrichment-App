"""Unit tests for AI analysis orchestration logic (mocked DB).

Tests success, malformed JSON, retries, and budget validation constraints.
"""

import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from google.genai.errors import ClientError

from app.adapters.fakes import (
    FakeAiEmptyOpportunitiesAdapter,
    FakeAiMalformedAdapter,
)
from app.adapters.gemini import GeminiAnalysisAdapter, _provider_error
from app.adapters.protocols import AiProviderRequestError, AnalysisRequest
from app.enrichment.analysis import AiOutputContractError, _automatic_retry_delay, run_ai_analysis
from app.enrichment.queue import ClaimedJob
from app.models.enums import AnalysisTrigger, JobType, SourceType


def _make_claimed_job() -> ClaimedJob:
    return ClaimedJob(
        job_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        job_type=JobType.INITIAL,
        prompt_snapshot="Analyze this company.",
        prompt_version=1,
        parent_job_id=None,
        selected_retry_sources=[],
        baseline_assessment_id=None,
        created_by_user_id=uuid.uuid4(),
    )


def _completed_source_attempt() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        source_type=SourceType.WEBSITE,
        request_target="https://example.com",
        normalized_snapshot={"name": "Acme"},
        raw_snapshot={"title": "Acme"},
        finished_at=datetime.now(UTC),
    )


def _field_evidence(*paths: str, evidence_ref: str = "source-attempt:test") -> list[dict]:
    return [
        {
            "fieldPath": path,
            "evidenceStatus": "INFERRED",
            "confidence": 0.8,
            "reason": "Supported by the supplied test evidence.",
            "evidenceRefs": [evidence_ref],
        }
        for path in paths
    ]


# ---------------------------------------------------------------------------
# Success Path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_ai_analysis_success() -> None:
    claimed = _make_claimed_job()

    mock_attempts = [_completed_source_attempt()]

    with (
            patch(
                "app.enrichment.analysis._load_successful_attempts",
                new_callable=AsyncMock,
                return_value=mock_attempts,
            ),
            patch(
                "app.enrichment.analysis._attach_contact_candidates",
                new_callable=AsyncMock,
                side_effect=lambda _company_id, snapshots: snapshots,
            ),
        patch("app.enrichment.analysis.get_settings") as mock_settings_fn,
        patch(
            "app.enrichment.analysis._calculate_next_assessment_version",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "app.enrichment.analysis._next_attempt_number",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "app.enrichment.analysis._promote_company_fields", new_callable=AsyncMock
        ) as mock_promote,
        patch(
            "app.enrichment.analysis.finish_job_done", new_callable=AsyncMock
        ) as mock_finish_done,
        patch("app.enrichment.analysis.SessionFactory") as mock_session_factory,
    ):
        mock_settings = MagicMock()
        mock_settings.ai_provider = "mock"
        mock_settings.ai_max_retries = 3
        mock_settings.ai_timeout_seconds = 120
        mock_settings.ai_retry_base_delay_seconds = 0
        mock_settings.ai_retry_max_delay_seconds = 0
        mock_settings_fn.return_value = mock_settings

        # Mock the async session contexts.
        mock_session = AsyncMock()
        mock_session.add = MagicMock()
        mock_tx = AsyncMock()
        mock_session.begin = MagicMock(return_value=mock_tx)
        mock_session_factory.return_value = mock_session
        mock_session.__aenter__.return_value = mock_session

        await run_ai_analysis(claimed, trigger=AnalysisTrigger.INITIAL)

        # Promoted fields and finished DONE should be called.
        mock_promote.assert_called_once()
        mock_finish_done.assert_called_once()


# ---------------------------------------------------------------------------
# Empty Opportunities Path (Should succeed without retry)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_ai_analysis_empty_opportunities_succeeds() -> None:
    claimed = _make_claimed_job()

    mock_attempts = [_completed_source_attempt()]

    # Use custom fake adapter that returns empty opportunities.
    adapter = FakeAiEmptyOpportunitiesAdapter()

    with (
            patch(
                "app.enrichment.analysis._load_successful_attempts",
                new_callable=AsyncMock,
                return_value=mock_attempts,
            ),
            patch(
                "app.enrichment.analysis._attach_contact_candidates",
                new_callable=AsyncMock,
                side_effect=lambda _company_id, snapshots: snapshots,
            ),
        patch("app.enrichment.analysis.get_settings") as mock_settings_fn,
        patch("app.enrichment.analysis.FakeAiAnalysisAdapter", return_value=adapter),
        patch(
            "app.enrichment.analysis._calculate_next_assessment_version",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "app.enrichment.analysis._next_attempt_number",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "app.enrichment.analysis._promote_company_fields", new_callable=AsyncMock
        ) as mock_promote,
        patch(
            "app.enrichment.analysis.finish_job_done", new_callable=AsyncMock
        ) as mock_finish_done,
        patch("app.enrichment.analysis.SessionFactory") as mock_session_factory,
    ):
        mock_settings = MagicMock()
        mock_settings.ai_provider = "mock"
        mock_settings.ai_max_retries = 3
        mock_settings.ai_timeout_seconds = 120
        mock_settings_fn.return_value = mock_settings

        mock_session = AsyncMock()
        mock_session.add = MagicMock()
        mock_tx = AsyncMock()
        mock_session.begin = MagicMock(return_value=mock_tx)
        mock_session_factory.return_value = mock_session
        mock_session.__aenter__.return_value = mock_session

        await run_ai_analysis(claimed, trigger=AnalysisTrigger.INITIAL)

        # Promoted fields and finished DONE should be called.
        mock_promote.assert_called_once()
        mock_finish_done.assert_called_once()


# ---------------------------------------------------------------------------
# Malformed Output Path (Must fail without fabricated assessment)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_ai_analysis_malformed_retries_and_fails() -> None:
    claimed = _make_claimed_job()

    mock_attempts = [_completed_source_attempt()]

    # Use malformed fake adapter.
    adapter = FakeAiMalformedAdapter()

    with (
            patch(
                "app.enrichment.analysis._load_successful_attempts",
                new_callable=AsyncMock,
                return_value=mock_attempts,
            ),
            patch(
                "app.enrichment.analysis._attach_contact_candidates",
                new_callable=AsyncMock,
                side_effect=lambda _company_id, snapshots: snapshots,
            ),
        patch("app.enrichment.analysis.get_settings") as mock_settings_fn,
        patch("app.enrichment.analysis.FakeAiAnalysisAdapter", return_value=adapter),
        patch(
            "app.enrichment.analysis._next_attempt_number",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "app.enrichment.analysis._promote_company_fields", new_callable=AsyncMock
        ) as mock_promote,
        patch(
            "app.enrichment.analysis.finish_job_done", new_callable=AsyncMock
        ) as mock_finish_done,
        patch(
            "app.enrichment.analysis.finish_job_failed", new_callable=AsyncMock
        ) as mock_finish_failed,
        patch("app.enrichment.analysis.SessionFactory") as mock_session_factory,
    ):
        mock_settings = MagicMock()
        mock_settings.ai_provider = "mock"
        mock_settings.ai_max_retries = 3
        mock_settings.ai_timeout_seconds = 120
        mock_settings.ai_retry_base_delay_seconds = 0
        mock_settings.ai_retry_max_delay_seconds = 0
        mock_settings_fn.return_value = mock_settings

        mock_session = AsyncMock()
        mock_session.add = MagicMock()
        mock_tx = AsyncMock()
        mock_session.begin = MagicMock(return_value=mock_tx)
        mock_session_factory.return_value = mock_session
        mock_session.__aenter__.return_value = mock_session

        await run_ai_analysis(claimed, trigger=AnalysisTrigger.INITIAL)

        mock_promote.assert_not_called()
        mock_finish_done.assert_not_called()
        mock_finish_failed.assert_called_once()


def test_gemini_rate_limit_exposes_sanitized_retry_metadata() -> None:
    translated = _provider_error(
        ClientError(
            429,
            {
                "error": {
                    "status": "RESOURCE_EXHAUSTED",
                    "details": [{"retryDelay": "7.5s"}],
                }
            },
        )
    )

    assert isinstance(translated, AiProviderRequestError)
    assert translated.status_code == 429
    assert translated.retryable is True
    assert translated.retry_after_seconds == 7.5
    assert str(translated) == "Gemini request failed."


def test_ai_retry_delay_prefers_provider_hint_and_uses_bounded_backoff() -> None:
    settings = SimpleNamespace(
        ai_retry_base_delay_seconds=5,
        ai_retry_max_delay_seconds=20,
    )
    rate_limit = AiProviderRequestError(
        "provider failed",
        status_code=429,
        retryable=True,
        retry_after_seconds=12,
    )

    assert _automatic_retry_delay(settings, 0, rate_limit) == 12
    assert _automatic_retry_delay(settings, 0, RuntimeError()) == 5
    assert _automatic_retry_delay(settings, 0, AiOutputContractError("invalid output")) == 0
    assert _automatic_retry_delay(settings, 1, RuntimeError()) == 10
    assert _automatic_retry_delay(settings, 3, RuntimeError()) == 20


def test_gemini_adapter_uses_configured_model(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.infrastructure.settings import Settings

    class _DummyClient:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.aio = MagicMock()

    monkeypatch.setattr("app.adapters.gemini.genai.Client", _DummyClient)

    adapter = GeminiAnalysisAdapter(
        Settings(gemini_api_key="secret", gemini_model="gemini-3.6-flash")
    )

    assert adapter.model_name == "gemini-3.6-flash"


@pytest.mark.asyncio
async def test_gemini_adapter_requests_structured_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.infrastructure.settings import Settings

    response = {
        "fitScore": 75,
        "opportunityTypes": [],
        "budgetSignal": "LOW",
        "companyStage": None,
        "techStack": [],
        "bantTimeline": None,
        "budgetEvidence": None,
        "fitNote": None,
        "callBrief": "Confirm the company's current priorities.",
        "background": None,
        "fieldEvidence": _field_evidence(
            "fitScore", "opportunityTypes", "budgetSignal", "callBrief"
        ),
    }
    generate_content = AsyncMock(return_value=SimpleNamespace(text=json.dumps(response)))
    client = SimpleNamespace(
        aio=SimpleNamespace(
            models=SimpleNamespace(generate_content=generate_content),
        )
    )
    monkeypatch.setattr("app.adapters.gemini.genai.Client", lambda **_: client)
    adapter = GeminiAnalysisAdapter(
        Settings(gemini_api_key="secret", gemini_model="gemini-3.6-flash")
    )
    request = AnalysisRequest(
        attempt_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        prompt_snapshot="Analyze only supported evidence.",
        prompt_version=1,
        source_snapshots=[
            {
                "evidence_ref": "source-attempt:test",
                "source_type": "WEBSITE",
                "normalized_data": {"name": "Acme"},
            }
        ],
        validation_feedback=[
            {"path": "fieldEvidence.0.fieldPath", "message": "Field required"}
        ],
    )

    output = await adapter.analyze(request)

    assert output == response
    call = generate_content.await_args
    assert call.kwargs["model"] == "gemini-3.6-flash"
    assert "Schema hint" not in call.kwargs["contents"]
    assert "sole business instruction" in call.kwargs["contents"]
    assert "background.summary concise (maximum 500 characters)" in call.kwargs["contents"]
    assert "Write every human-readable generated value in Vietnamese" in call.kwargs["contents"]
    assert "<source_evidence>" in call.kwargs["contents"]
    assert "<previous_validation_errors>" in call.kwargs["contents"]
    assert "fieldEvidence.0.fieldPath" in call.kwargs["contents"]
    config = call.kwargs["config"]
    assert request.prompt_snapshot in config.system_instruction
    assert "<mandatory_grounding_policy>" in config.system_instruction
    assert "Do not assert a factual company value" in config.system_instruction
    assert "mandatory grounding policy takes precedence" in config.system_instruction
    assert 'apply_when="Always: before reading source data' in config.system_instruction
    assert "fieldPath" in config.system_instruction
    assert "evidenceStatus" in config.system_instruction
    assert (
        "If opportunityTypes is empty because no opportunity is supported"
        in call.kwargs["contents"]
    )
    assert config.response_mime_type == "application/json"
    assert config.response_schema is None
    schema = config.response_json_schema
    assert schema["type"] == "object"
    assert set(schema["required"]) == set(schema["properties"])
    assert schema["properties"]["opportunityTypes"]["items"]["enum"] == [
        "STAFF_AUG",
        "AI_PLATFORM",
        "PROJECT_BASED",
        "SOLUTION_PARTNER",
    ]
    assert "minItems" not in schema["properties"]["opportunityTypes"]
    assert schema["properties"]["companyStage"]["type"] == ["string", "null"]
    serialized_schema = json.dumps(schema)
    assert "default" not in serialized_schema
    assert "minLength" not in serialized_schema
    assert "maxLength" not in serialized_schema


def test_ai_output_rejects_unsupported_enum_aliases() -> None:
    from app.enrichment.analysis import OpportunityAnalysisOutput

    with pytest.raises(ValueError):
        OpportunityAnalysisOutput.model_validate(
            {
                "fitScore": 80,
                "opportunityTypes": ["IT Consulting Partnership"],
                "budgetSignal": "Moderate",
                "callBrief": "Call brief.",
            }
        )


def test_missing_optional_background_is_not_fabricated() -> None:
    from app.enrichment.analysis import OpportunityAnalysisOutput

    output = OpportunityAnalysisOutput.model_validate(
        {
            "fitScore": 80,
            "opportunityTypes": ["STAFF_AUG"],
            "budgetSignal": "HIGH",
            "companyStage": "Growth",
            "techStack": ["Python"],
            "bantTimeline": "Q3 2026",
            "budgetEvidence": "Growing engineering demand.",
            "fitNote": "Good fit.",
            "callBrief": "Call brief.",
            "fieldEvidence": _field_evidence(
                "fitScore",
                "opportunityTypes",
                "budgetSignal",
                "companyStage",
                "techStack",
                "bantTimeline",
                "budgetEvidence",
                "fitNote",
                "callBrief",
            ),
        }
    )
    assert output.background is None


def test_ai_output_rejects_overlong_synthesized_summary() -> None:
    from app.enrichment.analysis import OpportunityAnalysisOutput

    with pytest.raises(ValueError):
        OpportunityAnalysisOutput.model_validate(
            {
                "fitScore": 80,
                "opportunityTypes": ["STAFF_AUG"],
                "budgetSignal": "HIGH",
                "callBrief": "Call brief.",
                "background": {"summary": "x" * 501},
            }
        )
