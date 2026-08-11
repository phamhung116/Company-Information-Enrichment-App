"""Dump a company's enrichment state and all persisted snapshots as JSON.

Usage:
  python -m scripts.dump_company_snapshot --company-id <uuid>
  python -m scripts.dump_company_snapshot --name "Helius Technologies"

The output is intentionally verbose so it can be used to inspect:
- company canonical + additional fields
- all source attempts
- raw and normalized source snapshots
- field provenance
- contacts, signals, and active assessment
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.companies.projections import company_summary
from app.companies.queries import get_company_detail
from app.infrastructure.db import SessionFactory
from app.models.tables import Company, FieldProvenance, SourceAttempt


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if is_dataclass(value):
        return asdict(value)
    return str(value)


async def _resolve_company(session, *, company_id: uuid.UUID | None, name: str | None) -> Company:
    if company_id is not None:
        company = await session.get(Company, company_id)
        if company is None:
            raise LookupError(f"Company not found for id={company_id}")
        return company

    if not name:
        raise ValueError("Either --company-id or --name is required.")

    company = await session.scalar(
        select(Company).where(Company.name.ilike(name.strip())).order_by(Company.created_at.desc())
    )
    if company is None:
        raise LookupError(f"Company not found for name={name!r}")
    return company


async def dump_company_snapshot(*, company_id: uuid.UUID | None, name: str | None) -> dict[str, Any]:
    async with SessionFactory() as session:
        company = await _resolve_company(session, company_id=company_id, name=name)
        detail = await get_company_detail(session, company.id)
        source_attempts = (
            await session.scalars(
                select(SourceAttempt)
                .where(SourceAttempt.company_id == company.id)
                .order_by(SourceAttempt.started_at.nullsfirst(), SourceAttempt.attempt_number)
            )
        ).all()
        provenance_rows = (
            await session.scalars(
                select(FieldProvenance)
                .where(FieldProvenance.company_id == company.id)
                .order_by(FieldProvenance.field_name, FieldProvenance.observed_at)
            )
        ).all()

        return {
            "company": company_summary(company).model_dump(),
            "detail": detail.model_dump(),
            "sourceAttempts": [
                {
                    "id": attempt.id,
                    "sourceType": attempt.source_type.value,
                    "status": attempt.status.value,
                    "attemptNumber": attempt.attempt_number,
                    "requestTarget": attempt.request_target,
                    "rawSnapshot": attempt.raw_snapshot,
                    "normalizedSnapshot": attempt.normalized_snapshot,
                    "snapshotHash": attempt.snapshot_hash,
                    "failureCode": attempt.failure_code,
                    "failureDetail": attempt.failure_detail,
                    "startedAt": attempt.started_at,
                    "finishedAt": attempt.finished_at,
                }
                for attempt in source_attempts
            ],
            "fieldProvenance": [
                {
                    "id": row.id,
                    "fieldName": row.field_name,
                    "origin": row.origin.value if row.origin else None,
                    "sourceAttemptId": row.source_attempt_id,
                    "analysisAttemptId": row.analysis_attempt_id,
                    "importRowId": row.import_row_id,
                    "sourceUrl": row.source_url,
                    "observedAt": row.observed_at,
                    "confidence": row.confidence,
                }
                for row in provenance_rows
            ],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dump a company's enrichment snapshots as JSON.")
    parser.add_argument("--company-id", type=uuid.UUID, default=None)
    parser.add_argument("--name", type=str, default=None)
    parser.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    args = parser.parse_args(argv)

    try:
        payload = asyncio.run(dump_company_snapshot(company_id=args.company_id, name=args.name))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.pretty:
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default))
    else:
        print(json.dumps(payload, ensure_ascii=False, default=_json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
