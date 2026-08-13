"""Source snapshot persistence, field merge, and provenance recording.

Implements fixed source precedence per spec.md (Q2 clarification):
  - Website   → contact, description, technology fields
  - LinkedIn  → industry, employee_count, contacts, posts
  - Careers   → signals only (no canonical field updates)
  - News      → signals only (no canonical field updates)
  - AI        → AI assessment fields only (handled by analysis.py)

shortDescription is the one explicit enrichment exception:
  Website may populate it (precedence); LinkedIn fills it only if Website
  has no value. It lives in company.additional_fields.

Only COMPLETED attempts contribute normalized_snapshot data.
Credentials, raw HTML, and cookies are never stored here.

See: specs/001-company-enrichment-mvp/data-model.md
See: specs/001-company-enrichment-mvp/spec.md §AC-036
"""

import hashlib
import json
import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.enrichment.normalize import normalize_crawl_payload
from app.models.enums import DataOrigin, SourceStatus, SourceType
from app.models.tables import Company, Contact, FieldProvenance, Signal, SourceAttempt
from app.services.financial_extractor import FinancialExtractionResult, extract_financial_data

logger = logging.getLogger("company_enrichment.enrichment.merge")


# ---------------------------------------------------------------------------
# Source precedence configuration
# ---------------------------------------------------------------------------

# Ordered list of sources per canonical Company field.
# First source in the list with a non-null value wins.
_FIELD_PRECEDENCE: dict[str, list[SourceType]] = {
    # Website-first contact and description fields
    "name": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "website": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "facebook": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "twitter": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "street": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "city": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "state": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "country": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "postcode": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "company_phone": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "description": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "keywords": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "technologies": [SourceType.WEBSITE, SourceType.LINKEDIN],
    # LinkedIn-first classification/headcount fields
    "industry": [SourceType.LINKEDIN, SourceType.WEBSITE],
    "employee_count": [SourceType.LINKEDIN, SourceType.WEBSITE],
    "founded_year": [SourceType.LINKEDIN, SourceType.WEBSITE],
    # LinkedIn-only
    "linkedin": [SourceType.LINKEDIN, SourceType.WEBSITE],
    "sic_codes": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "naics_codes": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "parent_company_name": [SourceType.LINKEDIN, SourceType.WEBSITE],
    "retail_locations": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "annual_revenue_usd": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "total_funding": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "latest_funding_round": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "latest_funding_amount": [SourceType.WEBSITE, SourceType.LINKEDIN],
    "last_raised_at": [SourceType.WEBSITE, SourceType.LINKEDIN],
}

# Maps normalized_snapshot keys → Company column names (when they differ)
_FIELD_ALIASES: dict[str, str] = {
    # stored in additional_fields.shortDescription — see _merge_short_description
    "description": "description",
}

# Company columns that are array-typed
_ARRAY_FIELDS: frozenset[str] = frozenset(
    {"keywords", "technologies", "sic_codes", "naics_codes", "potential_fit", "tech_stack"}
)

# Fields that go to company columns directly (not additional_fields)
_CANONICAL_COLUMNS: frozenset[str] = frozenset(
    {
        "name",
        "website",
        "linkedin",
        "facebook",
        "twitter",
        "street",
        "city",
        "state",
        "country",
        "postcode",
        "company_phone",
        "industry",
        "employee_count",
        "founded_year",
        "sic_codes",
        "naics_codes",
        "keywords",
        "technologies",
        "parent_company_name",
        "retail_locations",
        "annual_revenue_usd",
        "total_funding",
        "latest_funding_round",
        "latest_funding_amount",
        "last_raised_at",
    }
)

_FINANCIAL_CANONICAL_FIELDS: tuple[str, ...] = (
    "annual_revenue_usd",
    "total_funding",
    "latest_funding_round",
    "latest_funding_amount",
    "last_raised_at",
)


# ---------------------------------------------------------------------------
# Snapshot hash
# ---------------------------------------------------------------------------


def compute_snapshot_hash(normalized_snapshot: dict[str, Any]) -> str:
    """Compute a stable SHA-256 hex digest of a normalized snapshot dict.

    Used by the orchestrator to detect "useful change" in source-retry children.
    """
    serialized = json.dumps(normalized_snapshot, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Normalized snapshot construction
# ---------------------------------------------------------------------------


def build_normalized_snapshot(
    candidate_fields: dict[str, Any],
    *,
    source_type: SourceType,
) -> dict[str, Any]:
    """Sanitize and normalize raw adapter candidate_fields into a snapshot dict.

    Strips None values. Does not include raw HTML, credentials, or cookies.
    The returned dict is safe to store directly in source_attempts.normalized_snapshot.
    """
    snapshot: dict[str, Any] = {}
    for key, value in candidate_fields.items():
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, list) and not value:
            continue
        snapshot[key] = value
    return normalize_crawl_payload(snapshot, source_type=source_type)


def _cast_canonical_field(field: str, value: Any) -> Any:
    """Cast JSON scalar values to the appropriate Python type for SQLAlchemy."""
    if value is None:
        return None
    if field == "last_raised_at":
        if isinstance(value, str):
            try:
                return date.fromisoformat(value[:10])
            except ValueError:
                return None
    elif field in ("annual_revenue_usd", "total_funding", "latest_funding_amount"):
        if not isinstance(value, Decimal):
            try:
                return Decimal(str(value))
            except Exception:
                return None
    return value


# ---------------------------------------------------------------------------
# Merge engine
# ---------------------------------------------------------------------------


async def apply_source_merge(
    session: AsyncSession,
    *,
    company_id: uuid.UUID,
    completed_attempts: list[SourceAttempt],
) -> None:
    """Apply normalized snapshots from all COMPLETED attempts to the company.

    Precedence rules determine which source's value wins per field.
    Existing non-None values from higher-precedence sources are never overwritten.
    Provenance is recorded for every field that changes.

    ``completed_attempts`` must be COMPLETED attempts only; callers filter them.
    This function is idempotent: re-running with the same attempts produces the
    same canonical state (no new provenance rows are added if values are identical).
    """
    if not completed_attempts:
        return

    # Load current company state.
    company = await session.get(Company, company_id)
    if company is None:
        logger.error("merge_company_not_found", extra={"company_id": str(company_id)})
        return

    # Build per-source snapshot map for precedence resolution.
    source_snapshots: dict[SourceType, dict[str, Any]] = {}
    for attempt in completed_attempts:
        if attempt.normalized_snapshot:
            source_snapshots[attempt.source_type] = attempt.normalized_snapshot

    provenance_rows_result = list(
        (
            await session.scalars(
                select(FieldProvenance)
                .where(FieldProvenance.company_id == company_id)
                .order_by(FieldProvenance.observed_at.desc().nullslast(), FieldProvenance.id.desc())
            )
        ).all()
    )
    latest_origin: dict[str, DataOrigin] = {}
    for provenance in provenance_rows_result:
        latest_origin.setdefault(_normalized_field_key(provenance.field_name), provenance.origin)

    # Merge canonical Company columns
    updates: dict[str, Any] = {}
    provenance_rows: list[dict[str, Any]] = []

    for field, ordered_sources in _FIELD_PRECEDENCE.items():
        if field not in _CANONICAL_COLUMNS:
            continue  # handled separately (e.g. shortDescription)

        current_value = getattr(company, field, None)
        current_origin = latest_origin.get(_normalized_field_key(field))
        if current_value is not None and current_origin == DataOrigin.MANUAL:
            continue

        for source_type in ordered_sources:
            snapshot = source_snapshots.get(source_type)
            if snapshot is None:
                continue
            value = snapshot.get(field)
            value = _cast_canonical_field(field, value)
            if value is None:
                continue
            if value == current_value:
                break  # already set to same value

            current_source = _origin_to_source_type(current_origin)
            may_replace = current_value is None or (
                current_source in ordered_sources
                and ordered_sources.index(source_type) <= ordered_sources.index(current_source)
            )
            if may_replace:
                updates[field] = value
                current_value = value
                # Find the attempt for provenance.
                attempt = _find_attempt(completed_attempts, source_type)
                if attempt:
                    provenance_rows.append(
                        _make_provenance(
                            company_id=company_id,
                            field_name=field,
                            origin=_source_type_to_origin(source_type),
                            source_attempt_id=attempt.id,
                            source_url=attempt.request_target,
                            observed_at=attempt.finished_at,
                        )
                    )
                break
            break

    # Merge additional_fields
    _merge_additional_fields(
        company=company,
        source_snapshots=source_snapshots,
        completed_attempts=completed_attempts,
        updates=updates,
        provenance_rows=provenance_rows,
        company_id=company_id,
    )

    # Apply column updates
    if updates:
        await session.execute(update(Company).where(Company.id == company_id).values(**updates))

    # Insert Contact and Signal rows
    await _insert_contacts_and_signals(
        session=session,
        company_id=company_id,
        completed_attempts=completed_attempts,
    )

    # Persist provenance rows (upsert-like: insert if field not yet tracked)
    for prov in provenance_rows:
        await _upsert_provenance(session, prov)

    logger.info(
        "merge_applied",
        extra={
            "company_id": str(company_id),
            "fields_updated": list(updates.keys()),
            "provenance_rows": len(provenance_rows),
        },
    )


async def apply_financial_extraction(
    session: AsyncSession,
    *,
    company_id: uuid.UUID,
    completed_attempts: list[SourceAttempt],
) -> bool:
    """Run a financial-only extraction pass over completed website snapshots."""
    company = await session.get(Company, company_id)
    if company is None:
        return False

    corpus_text = _build_financial_corpus_text(completed_attempts)
    if not corpus_text:
        return False

    extracted = await extract_financial_data(corpus_text)
    updates, provenance_rows = _build_financial_updates(
        company=company,
        completed_attempts=completed_attempts,
        extracted=extracted,
    )
    if not updates:
        return False

    await session.execute(update(Company).where(Company.id == company_id).values(**updates))
    for prov in provenance_rows:
        await _upsert_provenance(session, prov)
    logger.info(
        "financial_pass_applied",
        extra={"company_id": str(company_id), "fields_updated": list(updates.keys())},
    )
    return True


def _merge_additional_fields(
    *,
    company: Company,
    source_snapshots: dict[SourceType, dict[str, Any]],
    completed_attempts: list[SourceAttempt],
    updates: dict[str, Any],
    provenance_rows: list[dict[str, Any]],
    company_id: uuid.UUID,
) -> None:
    """Merge additionalFields and apply the shortDescription exception."""
    merged_additional = dict(company.additional_fields or {})
    existing_short_desc = merged_additional.get("shortDescription")

    # Iterate from lowest to highest precedence for generic additional fields
    for source_type in (SourceType.WEBSITE, SourceType.LINKEDIN):
        snapshot = source_snapshots.get(source_type)
        if not snapshot:
            continue

        adds = snapshot.get("additionalFields")
        if adds and isinstance(adds, dict):
            for k, v in adds.items():
                if k == "shortDescription" and existing_short_desc:
                    continue  # preserve existing shortDescription
                merged_additional[k] = v
                attempt = _find_attempt(completed_attempts, source_type)
                if attempt:
                    provenance_rows.append(
                        _make_provenance(
                            company_id=company_id,
                            field_name=k,
                            origin=_source_type_to_origin(source_type),
                            source_attempt_id=attempt.id,
                            source_url=attempt.request_target,
                            observed_at=attempt.finished_at,
                        )
                    )

        # Apply the shortDescription exception logic explicitly
        desc_val = snapshot.get("description") or snapshot.get("shortDescription")
        if desc_val and not merged_additional.get("shortDescription"):
            merged_additional["shortDescription"] = desc_val
            attempt = _find_attempt(completed_attempts, source_type)
            if attempt:
                provenance_rows.append(
                    _make_provenance(
                        company_id=company_id,
                        field_name="shortDescription",
                        origin=_source_type_to_origin(source_type),
                        source_attempt_id=attempt.id,
                        source_url=attempt.request_target,
                        observed_at=attempt.finished_at,
                    )
                )

    if merged_additional != (company.additional_fields or {}):
        updates["additional_fields"] = merged_additional


def _build_financial_corpus_text(completed_attempts: list[SourceAttempt]) -> str:
    parts: list[str] = []
    for attempt in completed_attempts:
        if attempt.source_type != SourceType.WEBSITE:
            continue
        raw_snapshot = attempt.raw_snapshot or {}
        normalized_snapshot = attempt.normalized_snapshot or {}
        recovery_text = (
            raw_snapshot.get("recovery_text") if isinstance(raw_snapshot, dict) else None
        )
        if isinstance(recovery_text, str) and recovery_text.strip():
            parts.append(recovery_text.strip())
        for payload in (normalized_snapshot, raw_snapshot):
            if not isinstance(payload, dict):
                continue
            for key in ("description", "shortDescription", "name", "keywords", "technologies"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(value.strip())
                elif isinstance(value, list):
                    joined = " ".join(str(item).strip() for item in value if str(item).strip())
                    if joined:
                        parts.append(joined)
            additional = payload.get("additionalFields")
            if isinstance(additional, dict):
                for value in additional.values():
                    if isinstance(value, str) and value.strip():
                        parts.append(value.strip())
    return "\n\n".join(dict.fromkeys(parts))


def _build_financial_updates(
    *,
    company: Company,
    completed_attempts: list[SourceAttempt],
    extracted: FinancialExtractionResult,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    attempt = _find_attempt(completed_attempts, SourceType.WEBSITE)
    if attempt is None:
        return {}, []

    updates: dict[str, Any] = {}
    provenance_rows: list[dict[str, Any]] = []
    observed_at = attempt.finished_at or datetime.now(tz=UTC)
    extracted_map = {
        "annual_revenue_usd": extracted.annual_revenue_usd,
        "total_funding": extracted.total_funding,
        "latest_funding_round": extracted.latest_funding_round,
        "latest_funding_amount": extracted.latest_funding_amount,
        "last_raised_at": extracted.last_raised_at,
    }
    for field_name, value in extracted_map.items():
        if value is None:
            continue
        current_value = getattr(company, field_name, None)
        if current_value is not None and current_value == value:
            continue
        if current_value is not None:
            continue
        updates[field_name] = value
        provenance_rows.append(
            _make_provenance(
                company_id=company.id,
                field_name=field_name,
                origin=DataOrigin.WEBSITE,
                source_attempt_id=attempt.id,
                source_url=attempt.request_target,
                observed_at=observed_at,
            )
        )
    return updates, provenance_rows


async def _insert_contacts_and_signals(
    session: AsyncSession,
    *,
    company_id: uuid.UUID,
    completed_attempts: list[SourceAttempt],
) -> None:
    from sqlalchemy import delete

    completed_ids = [a.id for a in completed_attempts]
    if not completed_ids:
        return

    await session.execute(
        delete(Contact).where(
            Contact.company_id == company_id, Contact.source_attempt_id.in_(completed_ids)
        )
    )
    await session.execute(
        delete(Signal).where(
            Signal.company_id == company_id, Signal.source_attempt_id.in_(completed_ids)
        )
    )

    for attempt in completed_attempts:
        snapshot = attempt.normalized_snapshot
        if not snapshot:
            continue
        source_label = _source_type_label(attempt.source_type)

        people = snapshot.get("people") or []
        for p in people:
            session.add(
                Contact(
                    id=uuid.uuid4(),
                    company_id=company_id,
                    name=p.get("name") or "Unknown",
                    title=p.get("title"),
                    linkedin_url=p.get("linkedinUrl"),
                    predicted_email=p.get("predictedEmail"),
                    is_email_predicted=bool(p.get("predictedEmail")),
                    decision_making_role=p.get("decisionMakingRole"),
                    source_attempt_id=attempt.id,
                )
            )

        signals = snapshot.get("signals") or []
        for s in signals:
            event_date_val = s.get("event_date")
            if isinstance(event_date_val, str):
                try:
                    event_date_val = datetime.fromisoformat(event_date_val[:10]).date()
                except ValueError:
                    event_date_val = None

            signal_type = s.get("signal_type") or s.get("type") or "UNKNOWN"
            signal_content = _format_signal_content(
                signal_type=signal_type,
                content=s.get("content") or s.get("summary") or "",
                source_label=source_label,
                source_url=s.get("source_url") or attempt.request_target,
                evidence=s,
            )
            session.add(
                Signal(
                    id=uuid.uuid4(),
                    company_id=company_id,
                    signal_type=signal_type,
                    event_date=event_date_val,
                    content=signal_content,
                    verification_state=s.get("verification_state"),
                    source_url=s.get("source_url") or attempt.request_target,
                    source_attempt_id=attempt.id,
                )
            )


def _find_attempt(attempts: list[SourceAttempt], source_type: SourceType) -> SourceAttempt | None:
    for a in attempts:
        if a.source_type == source_type:
            return a
    return None


def _source_type_to_origin(source_type: SourceType) -> DataOrigin:
    mapping = {
        SourceType.WEBSITE: DataOrigin.WEBSITE,
        SourceType.LINKEDIN: DataOrigin.LINKEDIN,
        SourceType.CAREERS: DataOrigin.CAREERS,
        SourceType.NEWS: DataOrigin.NEWS,
    }
    return mapping[source_type]


def _source_type_label(source_type: SourceType) -> str:
    return {
        SourceType.WEBSITE: "Website",
        SourceType.LINKEDIN: "LinkedIn",
        SourceType.CAREERS: "Careers",
        SourceType.NEWS: "News",
    }[source_type]


def _origin_to_source_type(origin: DataOrigin | None) -> SourceType | None:
    return {
        DataOrigin.WEBSITE: SourceType.WEBSITE,
        DataOrigin.LINKEDIN: SourceType.LINKEDIN,
        DataOrigin.CAREERS: SourceType.CAREERS,
        DataOrigin.NEWS: SourceType.NEWS,
    }.get(origin)


def _normalized_field_key(value: str) -> str:
    return "".join(character for character in value.casefold() if character.isalnum())


def _format_signal_content(
    *,
    signal_type: str,
    content: str,
    source_label: str,
    source_url: str | None,
    evidence: dict[str, Any],
) -> str:
    base = content.strip()
    if signal_type == "HIRING":
        role_hint = _signal_role_hint(evidence, content=base)
        if role_hint:
            return f"{source_label} hiring signal: đang tuyển {role_hint}. Evidence: {base}"
        return (
            f"{source_label} hiring signal: có dấu hiệu đang tuyển dụng, "
            f"nhưng chưa xác định được vị trí cụ thể. Evidence: {base}"
        )
    if signal_type == "GROWTH":
        growth_hint = _signal_growth_hint(base, evidence=evidence, source_url=source_url)
        if growth_hint:
            return f"{source_label} growth signal: {growth_hint}. Evidence: {base}"
        return (
            f"{source_label} growth signal: có dấu hiệu tăng trưởng hoặc gọi vốn, "
            f"nhưng chưa xác định được vòng gọi vốn cụ thể. Evidence: {base}"
        )
    return base or f"{source_label} signal"


def _signal_role_hint(evidence: dict[str, Any], *, content: str) -> str | None:
    for key in ("role", "job_title", "jobTitle", "position", "title", "hiringRole"):
        value = evidence.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    text = content.casefold()
    for token in (
        "engineer",
        "developer",
        "designer",
        "sales",
        "marketing",
        "hr",
        "recruiter",
        "account executive",
        "customer success",
        "product manager",
        "data analyst",
        "operations",
    ):
        if token in text:
            return token
    return None


def _signal_growth_hint(
    content: str, *, evidence: dict[str, Any], source_url: str | None
) -> str | None:
    for key in ("round", "funding_round", "fundingRound", "event", "headline", "title"):
        value = evidence.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if source_url:
        return source_url
    text = content.casefold()
    for token in (
        "series a",
        "series b",
        "series c",
        "seed",
        "raised",
        "funding",
        "acquired",
        "launch",
        "expansion",
    ):
        if token in text:
            return token
    return None


def _make_provenance(
    *,
    company_id: uuid.UUID,
    field_name: str,
    origin: DataOrigin,
    source_attempt_id: uuid.UUID,
    source_url: str | None,
    observed_at: datetime | None,
) -> dict[str, Any]:
    return {
        "company_id": company_id,
        "field_name": field_name,
        "origin": origin,
        "source_attempt_id": source_attempt_id,
        "source_url": source_url,
        "observed_at": observed_at,
    }


async def _upsert_provenance(session: AsyncSession, prov: dict[str, Any]) -> None:
    """Insert a provenance row if the field is not yet tracked for this company."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    stmt = (
        pg_insert(FieldProvenance)
        .values(
            id=uuid.uuid4(),
            company_id=prov["company_id"],
            field_name=prov["field_name"],
            origin=prov["origin"],
            source_attempt_id=prov.get("source_attempt_id"),
            analysis_attempt_id=prov.get("analysis_attempt_id"),
            import_row_id=prov.get("import_row_id"),
            source_url=prov.get("source_url"),
            observed_at=prov.get("observed_at"),
            confidence=prov.get("confidence"),
        )
        .on_conflict_do_nothing()  # idempotent: don't overwrite existing provenance
    )
    await session.execute(stmt)


# ---------------------------------------------------------------------------
# Source attempt persistence helpers
# ---------------------------------------------------------------------------


async def persist_source_attempt_completed(
    session: AsyncSession,
    *,
    attempt: SourceAttempt,
    candidate_fields: dict[str, Any],
    evidence: dict[str, Any],
    observed_at: datetime,
) -> None:
    """Persist a COMPLETED source attempt's raw and normalized snapshots.

    raw_snapshot = sanitized evidence (no HTML, no credentials).
    normalized_snapshot = candidate_fields with empty values stripped.
    snapshot_hash = SHA-256 of normalized_snapshot.
    """
    normalized = build_normalized_snapshot(candidate_fields, source_type=attempt.source_type)
    snapshot_hash = compute_snapshot_hash(normalized)

    attempt.status = SourceStatus.COMPLETED
    attempt.raw_snapshot = evidence  # evidence already sanitized by adapter
    attempt.normalized_snapshot = normalized
    attempt.snapshot_hash = snapshot_hash
    attempt.finished_at = datetime.now(tz=UTC)
    await session.flush()


async def persist_source_attempt_failed(
    session: AsyncSession,
    *,
    attempt: SourceAttempt,
    failure_code: str,
    failure_detail: str,
) -> None:
    """Persist a FAILED source attempt."""
    attempt.status = SourceStatus.FAILED
    attempt.failure_code = failure_code
    attempt.failure_detail = failure_detail
    attempt.finished_at = datetime.now(tz=UTC)
    await session.flush()


async def persist_source_attempt_skipped(
    session: AsyncSession,
    *,
    attempt: SourceAttempt,
    failure_code: str,
    failure_detail: str,
) -> None:
    """Persist a SKIPPED source attempt (source reachable but no useful data)."""
    attempt.status = SourceStatus.SKIPPED
    attempt.failure_code = failure_code
    attempt.failure_detail = failure_detail
    attempt.finished_at = datetime.now(tz=UTC)
    await session.flush()
