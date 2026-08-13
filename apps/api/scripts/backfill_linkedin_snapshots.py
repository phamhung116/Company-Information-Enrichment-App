"""Backfill LinkedIn source_attempt normalized snapshots from stored raw actor payloads.

Usage:
  python -m scripts.backfill_linkedin_snapshots --dry-run
  python -m scripts.backfill_linkedin_snapshots

The script re-normalizes completed LinkedIn source attempts from the saved raw
actor payload structure. It is intentionally conservative:
- only completed LinkedIn attempts are considered
- only attempts with a raw_snapshot containing actor payloads are updated
- the update is skipped when the recomputed normalized snapshot is identical
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.adapters.linkedin import _map_company_profile_actor
from app.enrichment.merge import compute_snapshot_hash
from app.enrichment.normalize import normalize_crawl_payload
from app.infrastructure.db import SessionFactory
from app.models.enums import SourceStatus, SourceType
from app.models.tables import SourceAttempt


def _extract_company_profile_item(raw_snapshot: dict[str, Any]) -> dict[str, Any] | None:
    actors = raw_snapshot.get("actors")
    if not isinstance(actors, list):
        return None
    for actor in actors:
        if not isinstance(actor, dict):
            continue
        if actor.get("name") == "company_profile":
            candidate = dict(actor)
            candidate.pop("name", None)
            candidate.pop("source_url", None)
            return candidate
    return None


async def backfill_linkedin_snapshots(*, dry_run: bool) -> dict[str, int]:
    updated = 0
    skipped = 0
    unchanged = 0

    async with SessionFactory() as session:
        attempts = list(
            (
                await session.scalars(
                    select(SourceAttempt).where(
                        SourceAttempt.source_type == SourceType.LINKEDIN,
                        SourceAttempt.status == SourceStatus.COMPLETED,
                        SourceAttempt.raw_snapshot.is_not(None),
                    )
                )
            ).all()
        )

        for attempt in attempts:
            raw_snapshot = attempt.raw_snapshot or {}
            if not isinstance(raw_snapshot, dict):
                skipped += 1
                continue

            profile_item = _extract_company_profile_item(raw_snapshot)
            if profile_item is None:
                skipped += 1
                continue

            candidate_fields, _evidence = _map_company_profile_actor(
                profile_item, target_url=attempt.request_target or ""
            )
            normalized = normalize_crawl_payload(candidate_fields, source_type=SourceType.LINKEDIN)
            snapshot_hash = compute_snapshot_hash(normalized)

            if attempt.normalized_snapshot == normalized:
                unchanged += 1
                continue

            if dry_run:
                updated += 1
                continue

            attempt.normalized_snapshot = normalized
            attempt.snapshot_hash = snapshot_hash
            attempt.finished_at = attempt.finished_at or datetime.now(tz=UTC)
            updated += 1

        if not dry_run:
            await session.commit()

    return {"updated": updated, "skipped": skipped, "unchanged": unchanged}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backfill LinkedIn normalized snapshots.")
    parser.add_argument("--dry-run", action="store_true", help="Do not write changes.")
    args = parser.parse_args(argv)
    result = asyncio.run(backfill_linkedin_snapshots(dry_run=args.dry_run))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
