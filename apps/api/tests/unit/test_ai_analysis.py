"""Unit tests for AI analysis orchestration logic (mocked DB).

Tests success, malformed JSON, retries, and budget validation constraints.
"""

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.adapters.fakes import (
    FakeAiEmptyOpportunitiesAdapter,
    FakeAiMalformedAdapter,
)
from app.adapters.gemini import GeminiAnalysisAdapter
from app.adapters.protocols import AnalysisRequest
from app.enrichment.analysis import run_ai_analysis
from app.enrichment.queue import ClaimedJob
from app.models.enums import AnalysisTrigger, JobType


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


# ---------------------------------------------------------------------------
# Success Path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_ai_analysis_success() -> None:
    claimed = _make_claimed_job()

    mock_attempts = [
        MagicMock(
            source_type=MagicMock(value="WEBSITE"),
            request_target="https://example.com",
            normalized_snapshot={"name": "Acme"},
        )
    ]

    with (
        patch(
            "app.enrichment.analysis._load_successful_attempts",
            new_callable=AsyncMock,
            return_value=mock_attempts,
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

    mock_attempts = [
        MagicMock(
            source_type=MagicMock(value="WEBSITE"),
            request_target="https://example.com",
            normalized_snapshot={"name": "Acme"},
        )
    ]

    # Use custom fake adapter that returns empty opportunities.
    adapter = FakeAiEmptyOpportunitiesAdapter()

    with (
        patch(
            "app.enrichment.analysis._load_successful_attempts",
            new_callable=AsyncMock,
            return_value=mock_attempts,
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

    mock_attempts = [
        MagicMock(
            source_type=MagicMock(value="WEBSITE"),
            request_target="https://example.com",
            normalized_snapshot={"name": "Acme"},
        )
    ]

    # Use malformed fake adapter.
    adapter = FakeAiMalformedAdapter()

    with (
        patch(
            "app.enrichment.analysis._load_successful_attempts",
            new_callable=AsyncMock,
            return_value=mock_attempts,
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
    }
    generate_content = AsyncMock(
        return_value=SimpleNamespace(text=json.dumps(response))
    )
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
                "source_type": "WEBSITE",
                "normalized_snapshot": {"name": "Acme"},
            }
        ],
    )

    output = await adapter.analyze(request)

    assert output == response
    call = generate_content.await_args
    assert call.kwargs["model"] == "gemini-3.6-flash"
    assert "Schema hint" not in call.kwargs["contents"]
    assert "sole business instruction" in call.kwargs["contents"]
    assert "background.summary concise (maximum 500 characters)" in call.kwargs["contents"]
    assert "<source_evidence>" in call.kwargs["contents"]
    config = call.kwargs["config"]
    assert config.system_instruction == request.prompt_snapshot
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["properties"]["opportunityTypes"]["type"] == "array"
    assert "minItems" not in config.response_json_schema["properties"]["opportunityTypes"]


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
