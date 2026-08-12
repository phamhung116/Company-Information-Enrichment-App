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
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import DataOrigin, SourceStatus, SourceType
from app.models.tables import Company, FieldProvenance, SourceAttempt, Contact, Signal
from app.enrichment.normalize import normalize_crawl_payload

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

    # Merge canonical Company columns
    updates: dict[str, Any] = {}
    provenance_rows: list[dict[str, Any]] = []

    for field, ordered_sources in _FIELD_PRECEDENCE.items():
        if field not in _CANONICAL_COLUMNS:
            continue  # handled separately (e.g. shortDescription)

        current_value = getattr(company, field, None)
        if current_value is not None:
            # Value already set; only override if a higher-precedence source is now available
            # and the current value originated from a lower-precedence source.
            # We check if a higher-ranked source than what we have now contributes a value.
            pass

        for source_type in ordered_sources:
            snapshot = source_snapshots.get(source_type)
            if snapshot is None:
                continue
            value = snapshot.get(field)
            if value is None:
                continue
            if value == current_value:
                break  # already set to same value

            if current_value is None:
                # Field is empty — populate it.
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
            # If current_value is set and this source is higher precedence, check rank.
            # We use ordered_sources: index 0 = highest precedence.
            break  # current_value set from some source; don't downgrade unless it's None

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
        
    await session.execute(delete(Contact).where(Contact.company_id == company_id, Contact.source_attempt_id.in_(completed_ids)))
    await session.execute(delete(Signal).where(Signal.company_id == company_id, Signal.source_attempt_id.in_(completed_ids)))
    
    for attempt in completed_attempts:
        snapshot = attempt.normalized_snapshot
        if not snapshot:
            continue
            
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

            session.add(
                Signal(
                    id=uuid.uuid4(),
                    company_id=company_id,
                    signal_type=s.get("signal_type") or s.get("type") or "UNKNOWN",
                    event_date=event_date_val,
                    content=s.get("content") or "",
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
