"""PostgreSQL-backed LinkedIn throttle coordinator.

Enforces global (cross-worker) constraints:
  - LINKEDIN_MAX_CONCURRENCY: max simultaneous active leases (default 1)
  - LINKEDIN_MIN_INTERVAL_SECONDS: minimum seconds between request starts (default 5)

Uses SELECT FOR UPDATE on ProviderThrottleState to serialize concurrent
worker processes without application-level locks.

See: specs/001-company-enrichment-mvp/contracts/source-adapters.md §LinkedIn
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.tables import ProviderThrottleLease, ProviderThrottleState

logger = logging.getLogger("company_enrichment.linkedin_throttle")

_PROVIDER = "linkedin"
_DEFAULT_LEASE_DURATION_SECONDS = 120.0  # safety cap; released explicitly on finish


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThrottleAcquireResult:
    """Outcome of a throttle lease acquisition attempt."""

    acquired: bool
    lease_id: uuid.UUID | None = None
    wait_seconds: float | None = None  # set only when acquired=False


# ---------------------------------------------------------------------------
# Coordinator
# ---------------------------------------------------------------------------


class LinkedInThrottleCoordinator:
    """Manages shared LinkedIn request leases via the PostgreSQL throttle tables.

    All methods accept an *already-open* AsyncSession. Callers are responsible
    for committing (or rolling back) the transaction after calling acquire() or
    release(). expire_stale_leases() is called internally inside acquire() but
    may also be called independently by a maintenance job.
    """

    def __init__(
        self,
        max_concurrency: int = 1,
        min_interval_seconds: float = 5.0,
        lease_duration_seconds: float = _DEFAULT_LEASE_DURATION_SECONDS,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        if min_interval_seconds < 0:
            raise ValueError("min_interval_seconds must be >= 0")
        self._max_concurrency = max_concurrency
        self._min_interval_seconds = min_interval_seconds
        self._lease_duration_seconds = lease_duration_seconds

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def acquire(
        self,
        session: AsyncSession,
        *,
        attempt_id: uuid.UUID,
    ) -> ThrottleAcquireResult:
        """Try to acquire a throttle lease for the given source attempt.

        Must be called inside an open transaction. Caller must commit after
        a successful acquisition.

        Steps (all within the same transaction):
        1. UPSERT provider row and lock it FOR UPDATE (serialises all workers).
        2. Expire stale leases (releases any that passed their expires_at).
        3. Check max_concurrency — reject if limit reached.
        4. Check min_interval — reject if too soon after last request.
        5. Insert lease, increment active_leases, update last_request_started_at.
        """
        now = datetime.now(tz=UTC)

        # 1. Ensure the provider row exists and lock it exclusively.
        state = await self._upsert_and_lock(session, now=now)

        # 2. Expire any stale leases and adjust active_leases accordingly.
        expired = await self._expire_stale_leases_locked(session, now=now)
        if expired > 0:
            state = await self._refresh_state(session)

        # 3. Concurrency check.
        if state.active_leases >= self._max_concurrency:
            logger.info(
                "throttle_rejected_concurrency",
                extra={
                    "provider": _PROVIDER,
                    "attempt_id": str(attempt_id),
                    "active_leases": state.active_leases,
                    "max_concurrency": self._max_concurrency,
                },
            )
            return ThrottleAcquireResult(acquired=False, wait_seconds=self._min_interval_seconds)

        # 4. Minimum interval check.
        if state.last_request_started_at is not None:
            elapsed = (now - state.last_request_started_at).total_seconds()
            remaining = self._min_interval_seconds - elapsed
            if remaining > 0:
                logger.info(
                    "throttle_rejected_interval",
                    extra={
                        "provider": _PROVIDER,
                        "attempt_id": str(attempt_id),
                        "elapsed_seconds": round(elapsed, 2),
                        "wait_seconds": round(remaining, 2),
                    },
                )
                return ThrottleAcquireResult(acquired=False, wait_seconds=remaining)

        # 5. Acquire: insert lease and update state.
        lease_id = await self._insert_lease(session, attempt_id=attempt_id, now=now)
        await self._increment_leases(session, now=now)

        logger.info(
            "throttle_acquired",
            extra={
                "provider": _PROVIDER,
                "attempt_id": str(attempt_id),
                "lease_id": str(lease_id),
            },
        )
        return ThrottleAcquireResult(acquired=True, lease_id=lease_id)

    async def release(
        self,
        session: AsyncSession,
        *,
        attempt_id: uuid.UUID,
    ) -> None:
        """Release the lease held by the given source attempt.

        Marks the lease as released and decrements active_leases.
        Safe to call even if the lease was already released (idempotent).
        Caller must commit the transaction.
        """
        now = datetime.now(tz=UTC)

        result = await session.execute(
            update(ProviderThrottleLease)
            .where(
                ProviderThrottleLease.source_attempt_id == attempt_id,
                ProviderThrottleLease.provider == _PROVIDER,
                ProviderThrottleLease.released_at.is_(None),
            )
            .values(released_at=now)
            .returning(ProviderThrottleLease.id)
        )
        released_rows = result.fetchall()
        count = len(released_rows)

        if count > 0:
            # Decrement active_leases without going below 0.
            await session.execute(
                update(ProviderThrottleState)
                .where(
                    ProviderThrottleState.provider == _PROVIDER,
                    ProviderThrottleState.active_leases > 0,
                )
                .values(active_leases=ProviderThrottleState.active_leases - count)
            )
            logger.info(
                "throttle_released",
                extra={
                    "provider": _PROVIDER,
                    "attempt_id": str(attempt_id),
                    "released_count": count,
                },
            )
        else:
            logger.debug(
                "throttle_release_noop",
                extra={"provider": _PROVIDER, "attempt_id": str(attempt_id)},
            )

    async def expire_stale_leases(self, session: AsyncSession) -> int:
        """Release all leases whose expires_at has passed.

        Returns the number of leases expired. This is a public maintenance
        entry point; acquire() also calls an internal variant.
        Caller must commit the transaction.
        """
        now = datetime.now(tz=UTC)
        count = await self._expire_stale_leases_locked(session, now=now)
        if count > 0:
            logger.warning(
                "throttle_leases_expired",
                extra={"provider": _PROVIDER, "expired_count": count},
            )
        return count

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _upsert_and_lock(
        self, session: AsyncSession, *, now: datetime
    ) -> ProviderThrottleState:
        """INSERT provider row if absent, then SELECT FOR UPDATE to lock it."""
        stmt = pg_insert(ProviderThrottleState).values(
            provider=_PROVIDER,
            active_leases=0,
            last_request_started_at=None,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_nothing(index_elements=["provider"])
        await session.execute(stmt)

        return await self._refresh_state(session, for_update=True)

    async def _refresh_state(
        self, session: AsyncSession, *, for_update: bool = False
    ) -> ProviderThrottleState:
        """Load the provider throttle state row, optionally with a row lock."""
        q = select(ProviderThrottleState).where(ProviderThrottleState.provider == _PROVIDER)
        if for_update:
            q = q.with_for_update()
        row = await session.scalar(q)
        if row is None:
            raise RuntimeError(f"ProviderThrottleState row missing for provider '{_PROVIDER}'")
        return row

    async def _expire_stale_leases_locked(self, session: AsyncSession, *, now: datetime) -> int:
        """Mark expired leases as released and decrement active_leases.

        This runs inside the FOR UPDATE lock established by _upsert_and_lock.
        """
        result = await session.execute(
            update(ProviderThrottleLease)
            .where(
                ProviderThrottleLease.provider == _PROVIDER,
                ProviderThrottleLease.expires_at < now,
                ProviderThrottleLease.released_at.is_(None),
            )
            .values(released_at=now)
            .returning(ProviderThrottleLease.id)
        )
        expired_ids = result.fetchall()
        count = len(expired_ids)
        if count > 0:
            await session.execute(
                update(ProviderThrottleState)
                .where(
                    ProviderThrottleState.provider == _PROVIDER,
                    ProviderThrottleState.active_leases >= count,
                )
                .values(active_leases=ProviderThrottleState.active_leases - count)
            )
            # Handle edge case: active_leases < count (shouldn't happen but be safe).
            await session.execute(
                update(ProviderThrottleState)
                .where(
                    ProviderThrottleState.provider == _PROVIDER,
                    ProviderThrottleState.active_leases < count,
                )
                .values(active_leases=0)
            )
        return count

    async def _insert_lease(
        self,
        session: AsyncSession,
        *,
        attempt_id: uuid.UUID,
        now: datetime,
    ) -> uuid.UUID:
        """Insert a new ProviderThrottleLease row and return its id."""
        lease_id = uuid.uuid4()
        expires_at = now + timedelta(seconds=self._lease_duration_seconds)
        lease = ProviderThrottleLease(
            id=lease_id,
            source_attempt_id=attempt_id,
            provider=_PROVIDER,
            acquired_at=now,
            expires_at=expires_at,
        )
        session.add(lease)
        await session.flush()
        return lease_id

    async def _increment_leases(self, session: AsyncSession, *, now: datetime) -> None:
        """Increment active_leases and set last_request_started_at."""
        await session.execute(
            update(ProviderThrottleState)
            .where(ProviderThrottleState.provider == _PROVIDER)
            .values(
                active_leases=ProviderThrottleState.active_leases + 1,
                last_request_started_at=now,
                updated_at=now,
            )
        )
