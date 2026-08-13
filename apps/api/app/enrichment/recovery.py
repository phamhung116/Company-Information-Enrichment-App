import logging
import uuid
from datetime import UTC, datetime
import json
from decimal import Decimal
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.protocols import RecoveryAdapter, RecoveryRequest
from app.enrichment.merge import _CANONICAL_COLUMNS, _make_provenance, _upsert_provenance
from app.models.enums import DataOrigin, SourceType
from app.models.tables import Company, SourceAttempt

logger = logging.getLogger("company_enrichment.enrichment.recovery")


def _cast_recovered_field(field: str, value: Any) -> Any:
    if value is None:
        return None
    if field == "last_raised_at" and isinstance(value, str):
        try:
            return datetime.fromisoformat(value[:10]).date()
        except ValueError:
            return None
    if field in {"employee_count", "founded_year", "retail_locations", "fit_score"}:
        if isinstance(value, bool):
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if field in {"annual_revenue_usd", "total_funding", "latest_funding_amount"}:
        if isinstance(value, Decimal):
            return value
        try:
            return Decimal(str(value))
        except Exception:
            return None
    return value


def _normalize_employee_count_value(value: Any) -> tuple[int | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, None
    if isinstance(value, int):
        return value, None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None, None
        try:
            return int(text), None
        except ValueError:
            return None, text
    return None, None


async def run_llm_recovery(
    session: AsyncSession,
    *,
    company_id: uuid.UUID,
    completed_attempts: list[SourceAttempt],
    adapter: RecoveryAdapter | None,
) -> None:
    """Run the LLM recovery process to fill missing canonical fields and fix malformed ones."""
    if not adapter:
        return

    company = await session.get(Company, company_id)
    if not company:
        return

    unmapped_evidence: list[dict[str, object]] = []
    recovery_sources: list[dict[str, object]] = []
    for attempt in completed_attempts:
        raw_snapshot = attempt.raw_snapshot or {}
        normalized_snapshot = attempt.normalized_snapshot or {}
        if raw_snapshot or normalized_snapshot:
            source_payload = {
                "attempt_id": str(attempt.id),
                "source_type": attempt.source_type.value,
                "raw_snapshot": raw_snapshot,
                "normalized_snapshot": normalized_snapshot,
            }
            unmapped_evidence.append(source_payload)
            recovery_sources.append(source_payload)

    recovery_text = json.dumps(
        recovery_sources,
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )

    if not recovery_sources:
        logger.info(
            "llm_recovery_skipped",
            extra={"company_id": str(company_id), "reason": "no_recovery_evidence"},
        )
        return

    # Gather mapped canonical fields and identify missing ones
    mapped_fields = {}
    missing_fields = []
    for col in _CANONICAL_COLUMNS:
        val = getattr(company, col, None)
        if val in (None, "", [], {}):
            missing_fields.append(col)
        else:
            mapped_fields[col] = val

    if not missing_fields and not mapped_fields:
        return

    request = RecoveryRequest(
        company_id=company_id,
        missing_fields=missing_fields,
        mapped_fields=mapped_fields,
        unmapped_evidence=unmapped_evidence,
        recovery_text=recovery_text,
    )

    try:
        recovered = await adapter.recover(request)
    except Exception as exc:
        logger.warning(
            "llm_recovery_failed",
            extra={"company_id": str(company_id), "error": str(exc)},
        )
        return

    if not recovered:
        return

    # Filter only canonical columns and prepare updates
    updates = {}
    additional_field_updates = dict(company.additional_fields or {})
    provenance_rows = []

    for k, v in recovered.items():
        if k not in _CANONICAL_COLUMNS or v in (None, "", [], {}):
            continue

        if k == "employee_count":
            numeric_value, formatted_value = _normalize_employee_count_value(v)
            if numeric_value is not None:
                v = numeric_value
            elif formatted_value is not None:
                additional_field_updates["employeeCountFormatted"] = formatted_value
                provenance_rows.append(
                    _make_provenance(
                        company_id=company_id,
                        field_name="employeeCountFormatted",
                        origin=DataOrigin.LLM_RECOVERY,
                        source_attempt_id=completed_attempts[0].id,
                        source_url=None,
                        observed_at=datetime.now(tz=UTC),
                    )
                )
                continue
            else:
                continue
        else:
            v = _cast_recovered_field(k, v)
            if v in (None, "", [], {}):
                continue

        # Only update if value actually changed/is new
        current_val = getattr(company, k, None)
        if current_val != v:
            updates[k] = v
            provenance_rows.append(
                _make_provenance(
                    company_id=company_id,
                    field_name=k,
                    origin=DataOrigin.LLM_RECOVERY,
                    source_attempt_id=completed_attempts[0].id,
                    source_url=None,
                    observed_at=datetime.now(tz=UTC),
                )
            )

    if additional_field_updates != (company.additional_fields or {}):
        updates["additional_fields"] = additional_field_updates

    if updates:
        await session.execute(update(Company).where(Company.id == company_id).values(**updates))
        for prov in provenance_rows:
            await _upsert_provenance(session, prov)

        logger.info(
            "llm_recovery_applied",
            extra={"company_id": str(company_id), "updates": list(updates.keys())},
        )
