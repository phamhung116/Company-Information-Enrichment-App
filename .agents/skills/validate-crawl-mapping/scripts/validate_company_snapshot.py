#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROOT = Path(__file__).resolve().parents[4]
API_ROOT = ROOT / "apps" / "api"
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.companies.projections import company_summary  # noqa: E402
from app.infrastructure.settings import get_settings  # noqa: E402
from app.models.tables import Company, Contact, OpportunityAssessment, Signal, SourceAttempt  # noqa: E402

from validate_crawl_mapping import validate_record, render_text  # noqa: E402


def _json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    return str(value)


def _candidate_database_urls() -> list[str]:
    candidates = [get_settings().database_url.strip()]
    expanded: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        expanded.append(candidate)
        try:
            url = make_url(candidate)
        except Exception:
            continue
        if url.host == "db":
            for host in ("host.docker.internal", "localhost", "127.0.0.1"):
                fallback = str(url.set(host=host))
                if fallback not in seen:
                    seen.add(fallback)
                    expanded.append(fallback)
    return expanded


def _safe_db_label(database_url: str) -> str:
    try:
        url = make_url(database_url)
    except Exception:
        return "<invalid database url>"
    host = url.host or "<no-host>"
    port = f":{url.port}" if url.port else ""
    database = url.database or "<no-db>"
    return f"{url.drivername}://{host}{port}/{database}"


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


async def _load_payload(*, company_id: uuid.UUID | None, name: str | None) -> dict[str, Any]:
    errors: list[str] = []
    for database_url in _candidate_database_urls():
        engine = create_async_engine(database_url, pool_pre_ping=True)
        session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
        try:
            async with session_factory() as session:
                company = await _resolve_company(session, company_id=company_id, name=name)
                assessment = await session.scalar(
                    select(OpportunityAssessment)
                    .where(OpportunityAssessment.company_id == company.id)
                    .order_by(OpportunityAssessment.assessment_version.desc())
                )
                summary = company_summary(company, assessment)
                source_urls = []
                if company.website:
                    source_urls.append(company.website)
                if company.linkedin:
                    source_urls.append(company.linkedin)
                source_urls.extend(
                    [
                        attempt.request_target
                        for attempt in (
                            await session.scalars(
                                select(SourceAttempt)
                                .where(SourceAttempt.company_id == company.id)
                                .order_by(
                                    SourceAttempt.started_at.nullsfirst(),
                                    SourceAttempt.attempt_number,
                                )
                            )
                        ).all()
                        if attempt.request_target
                    ]
                )
                people = (
                    await session.scalars(
                        select(Contact).where(Contact.company_id == company.id).order_by(Contact.created_at)
                    )
                ).all()
                signals = (
                    await session.scalars(
                        select(Signal).where(Signal.company_id == company.id).order_by(Signal.created_at)
                    )
                ).all()
                return {
                    "company": {
                        "id": str(company.id),
                        "name": company.name,
                        "normalizedName": company.normalized_name,
                    },
                    "detail": {
                        "canonicalFields": summary.canonical_fields.model_dump(by_alias=True),
                        "additionalFields": summary.additional_fields,
                        "sourceUrls": source_urls,
                        "people": [
                            {
                                "name": person.name,
                                "title": person.title,
                                "linkedinUrl": person.linkedin_url,
                                "predictedEmail": person.predicted_email,
                                "decisionMakingRole": person.decision_making_role,
                            }
                            for person in people
                        ],
                        "signals": [
                            {
                                "type": signal.signal_type,
                                "summary": signal.content,
                                "observedAt": signal.created_at,
                                "sourceUrl": signal.source_url,
                            }
                            for signal in signals
                        ],
                        "opportunityAssessment": assessment.id if assessment else None,
                    },
                }
        except Exception as exc:
            errors.append(f"{_safe_db_label(database_url)}: {exc}")
        finally:
            await engine.dispose()

    raise RuntimeError("Could not connect to database using any candidate URL: " + " | ".join(errors))


def _build_validation_record(payload: dict[str, Any]) -> dict[str, Any]:
    detail = payload["detail"]
    canonical = detail.get("canonicalFields") or {}
    additional = detail.get("additionalFields") or {}
    raw_values = detail.get("rawValues") or detail.get("raw_values") or {}
    return {
        "canonicalFields": canonical,
        "additionalFields": additional,
        "rawValues": raw_values,
        "meta": payload["company"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Load a company from DB and validate its crawl mapping.",
        epilog=(
            "Examples:\n"
            "  python .agents\\skills\\validate-crawl-mapping\\scripts\\validate_company_snapshot.py "
            "--name \"Adventus.io\"\n"
            "  python .agents\\skills\\validate-crawl-mapping\\scripts\\validate_company_snapshot.py "
            "--company-id <uuid> --format json --pretty"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--company-id", type=uuid.UUID, default=None)
    parser.add_argument("--name", type=str, default=None)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print the snapshot payload.")
    args = parser.parse_args(argv)

    try:
        payload = asyncio.run(_load_payload(company_id=args.company_id, name=args.name))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    record = _build_validation_record(payload)
    report = validate_record(record, 1)
    report["index"] = 1

    if args.pretty:
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default))
        print()

    if args.format == "text":
        print(render_text(report))
        print(f"summary: {1 - (1 if report['errors'] else 0)} passed, {1 if report['errors'] else 0} failed, 1 total")
    else:
        print(json.dumps({"payload": payload, "report": report}, ensure_ascii=False, default=_json_default))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
