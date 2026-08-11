import uuid
from datetime import datetime, timedelta, timezone

import pytest

from unittest.mock import AsyncMock

from app.adapters.protocols import FailureCode, failed_result
from app.adapters.linkedin import ApifyLinkedInAdapter
from app.adapters.protocols import SourceRequest
from app.infrastructure.settings import Settings
from app.models.enums import SourceType


def _make_request(seconds: int) -> SourceRequest:
    return SourceRequest(
        attempt_id=uuid.uuid4(),
        company_id=uuid.uuid4(),
        source_type=SourceType.LINKEDIN,
        target="https://www.linkedin.com/company/minimax-ai/",
        deadline=datetime.now(tz=timezone.utc) + timedelta(seconds=seconds),
    )


@pytest.mark.asyncio
async def test_linkedin_times_out_before_waiting_past_deadline(monkeypatch: pytest.MonkeyPatch):
    settings = Settings(linkedin_enabled=True, apify_api_token="token")
    adapter = ApifyLinkedInAdapter(throttle=None, settings=settings)  # type: ignore[arg-type]

    async def fake_acquire(*args, **kwargs):
        return None, 60.0

    monkeypatch.setattr(adapter, "_acquire_lease", fake_acquire)

    result = await adapter.collect(_make_request(5))

    assert result.outcome == "FAILED"
    assert result.failure_code.value == "SOURCE_TIMEOUT"


@pytest.mark.asyncio
async def test_linkedin_continues_after_non_terminal_actor_failure(monkeypatch: pytest.MonkeyPatch):
    settings = Settings(
        linkedin_enabled=True,
        apify_api_token="token",
        apify_actor_id="profile-actor",
        apify_posts_actor_id="posts-actor",
        apify_employees_actor_id="employees-actor",
    )
    adapter = ApifyLinkedInAdapter(throttle=None, settings=settings)  # type: ignore[arg-type]

    calls: list[str] = []

    async def fake_run_actor(*args, **kwargs):
        actor = kwargs["actor"]
        calls.append(actor.name)
        if actor.kind == "company_profile":
            return failed_result(
                SourceType.LINKEDIN,
                failure_code=FailureCode.SOURCE_NO_DATA,
                failure_detail="No company profile data.",
                observed_at=datetime.now(tz=timezone.utc),
            )
        if actor.kind == "posts":
            return (
                {"signals": [{"type": "LINKEDIN_POST", "content": "post"}], "additionalFields": {}},
                {"source_url": kwargs["target_url"], "post_count": 1},
            )
        return (
            {
                "people": [{"name": "Jane Doe"}],
                "employee_count": 1,
                "additionalFields": {},
            },
            {"source_url": kwargs["target_url"], "employee_count": 1},
        )

    monkeypatch.setattr(adapter, "_run_actor", fake_run_actor)
    monkeypatch.setattr(adapter, "_acquire_lease", AsyncMock(return_value=(uuid.uuid4(), None)))
    monkeypatch.setattr(adapter, "_release_lease", AsyncMock(return_value=None))

    result = await adapter._run_all_actors(
        request=_make_request(30),
        normalized_url="https://www.linkedin.com/company/minimax-ai/",
        lease_id=uuid.uuid4(),
    )

    assert calls == ["company_profile", "company_posts", "company_employees"]
    assert result.outcome == "SUCCEEDED"
    assert result.candidate_fields.get("people")
    assert result.candidate_fields.get("signals")
