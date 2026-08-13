"""Unit tests for the LinkedIn throttle coordinator (pure logic, mocked DB).

These tests do NOT require a live PostgreSQL connection. They patch the
SQLAlchemy session to verify the coordinator's control flow.

For DB-integrated throttle tests that run against a real database, see:
  tests/integration/test_linkedin_throttle.py  (T029)
"""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.infrastructure.linkedin_throttle import (
    LinkedInThrottleCoordinator,
    ThrottleAcquireResult,
)


def _now() -> datetime:
    return datetime.now(tz=UTC)


def _make_state(
    active_leases: int = 0,
    last_request_started_at: datetime | None = None,
) -> MagicMock:
    state = MagicMock()
    state.active_leases = active_leases
    state.last_request_started_at = last_request_started_at
    state.provider = "linkedin"
    return state


def _make_coordinator(**kwargs) -> LinkedInThrottleCoordinator:
    defaults = {
        "max_concurrency": 1,
        "min_interval_seconds": 5.0,
        "lease_duration_seconds": 60.0,
    }
    defaults.update(kwargs)
    return LinkedInThrottleCoordinator(**defaults)


# ---------------------------------------------------------------------------
# ThrottleAcquireResult
# ---------------------------------------------------------------------------


def test_acquire_result_acquired() -> None:
    lease_id = uuid.uuid4()
    result = ThrottleAcquireResult(acquired=True, lease_id=lease_id)
    assert result.acquired is True
    assert result.lease_id == lease_id
    assert result.wait_seconds is None


def test_acquire_result_rejected() -> None:
    result = ThrottleAcquireResult(acquired=False, wait_seconds=3.5)
    assert result.acquired is False
    assert result.lease_id is None
    assert result.wait_seconds == 3.5


# ---------------------------------------------------------------------------
# Constructor validation
# ---------------------------------------------------------------------------


def test_coordinator_rejects_zero_concurrency() -> None:
    with pytest.raises(ValueError, match="max_concurrency"):
        LinkedInThrottleCoordinator(max_concurrency=0)


def test_coordinator_rejects_negative_interval() -> None:
    with pytest.raises(ValueError, match="min_interval_seconds"):
        LinkedInThrottleCoordinator(min_interval_seconds=-1.0)


def test_coordinator_accepts_valid_config() -> None:
    c = LinkedInThrottleCoordinator(
        max_concurrency=2,
        min_interval_seconds=10.0,
        lease_duration_seconds=120.0,
    )
    assert c._max_concurrency == 2
    assert c._min_interval_seconds == 10.0


# ---------------------------------------------------------------------------
# acquire() — concurrency rejection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acquire_rejected_when_max_concurrency_reached() -> None:
    coordinator = _make_coordinator(max_concurrency=1)
    session = AsyncMock()

    # State has 1 active lease (at the limit).
    state_full = _make_state(active_leases=1)

    with (
        patch.object(
            coordinator, "_upsert_and_lock", new_callable=AsyncMock, return_value=state_full
        ),
        patch.object(
            coordinator, "_expire_stale_leases_locked", new_callable=AsyncMock, return_value=0
        ),
    ):
        result = await coordinator.acquire(session, attempt_id=uuid.uuid4())

    assert result.acquired is False
    assert result.wait_seconds is not None


# ---------------------------------------------------------------------------
# acquire() — interval rejection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acquire_rejected_when_interval_not_elapsed() -> None:
    coordinator = _make_coordinator(min_interval_seconds=10.0)
    session = AsyncMock()

    # Last request started 3 seconds ago → 7 seconds remaining.
    recent = _now() - timedelta(seconds=3)
    state_recent = _make_state(active_leases=0, last_request_started_at=recent)

    with (
        patch.object(
            coordinator, "_upsert_and_lock", new_callable=AsyncMock, return_value=state_recent
        ),
        patch.object(
            coordinator, "_expire_stale_leases_locked", new_callable=AsyncMock, return_value=0
        ),
    ):
        result = await coordinator.acquire(session, attempt_id=uuid.uuid4())

    assert result.acquired is False
    assert result.wait_seconds is not None
    assert 6.5 <= result.wait_seconds <= 7.5  # allow ~0.5s tolerance


# ---------------------------------------------------------------------------
# acquire() — success
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acquire_succeeds_when_slot_available() -> None:
    coordinator = _make_coordinator()
    session = AsyncMock()

    # No active leases, last request > min_interval seconds ago.
    old_ts = _now() - timedelta(seconds=30)
    state_free = _make_state(active_leases=0, last_request_started_at=old_ts)

    lease_id = uuid.uuid4()

    with (
        patch.object(
            coordinator, "_upsert_and_lock", new_callable=AsyncMock, return_value=state_free
        ),
        patch.object(
            coordinator, "_expire_stale_leases_locked", new_callable=AsyncMock, return_value=0
        ),
        patch.object(coordinator, "_insert_lease", new_callable=AsyncMock, return_value=lease_id),
        patch.object(coordinator, "_increment_leases", new_callable=AsyncMock),
    ):
        result = await coordinator.acquire(session, attempt_id=uuid.uuid4())

    assert result.acquired is True
    assert result.lease_id == lease_id


@pytest.mark.asyncio
async def test_acquire_succeeds_with_no_previous_request() -> None:
    """First request ever (last_request_started_at is None) should be granted."""
    coordinator = _make_coordinator()
    session = AsyncMock()

    state_fresh = _make_state(active_leases=0, last_request_started_at=None)
    lease_id = uuid.uuid4()

    with (
        patch.object(
            coordinator, "_upsert_and_lock", new_callable=AsyncMock, return_value=state_fresh
        ),
        patch.object(
            coordinator, "_expire_stale_leases_locked", new_callable=AsyncMock, return_value=0
        ),
        patch.object(coordinator, "_insert_lease", new_callable=AsyncMock, return_value=lease_id),
        patch.object(coordinator, "_increment_leases", new_callable=AsyncMock),
    ):
        result = await coordinator.acquire(session, attempt_id=uuid.uuid4())

    assert result.acquired is True


# ---------------------------------------------------------------------------
# acquire() — stale lease expiry adjusts available slots
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_acquire_after_stale_expiry_grants_slot() -> None:
    """If active_leases=1 but a stale lease is expired, slot becomes free."""
    coordinator = _make_coordinator(max_concurrency=1)
    session = AsyncMock()

    state_full = _make_state(
        active_leases=1, last_request_started_at=_now() - timedelta(seconds=30)
    )
    state_after_expire = _make_state(
        active_leases=0, last_request_started_at=_now() - timedelta(seconds=30)
    )

    lease_id = uuid.uuid4()

    with (
        patch.object(
            coordinator, "_upsert_and_lock", new_callable=AsyncMock, return_value=state_full
        ),
        patch.object(
            coordinator, "_expire_stale_leases_locked", new_callable=AsyncMock, return_value=1
        ),
        patch.object(
            coordinator, "_refresh_state", new_callable=AsyncMock, return_value=state_after_expire
        ),
        patch.object(coordinator, "_insert_lease", new_callable=AsyncMock, return_value=lease_id),
        patch.object(coordinator, "_increment_leases", new_callable=AsyncMock),
    ):
        result = await coordinator.acquire(session, attempt_id=uuid.uuid4())

    assert result.acquired is True
    assert result.lease_id == lease_id
