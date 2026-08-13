"""Normalize raw crawl output into the project company schema.

This module is the runtime counterpart of the crawl-normalize-output skill.
It only reshapes and cleans data that already exists in the crawl payload.
It never invents missing values.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.models.enums import SourceType

APOLLO_LISTS_ALIASES = {"apolloLists;"}

CANONICAL_OUTPUT_FIELDS: tuple[str, ...] = (
    "name",
    "website",
    "linkedin",
    "facebook",
    "twitter",
    "company_phone",
    "street",
    "city",
    "state",
    "country",
    "postcode",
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
    "fit_score",
    "company_stage",
    "budget_signal",
    "budget_signal_origin",
    "potential_fit",
    "tech_stack",
    "bant_timeline",
    "budget_evidence",
    "fit_note",
    "bg_summary",
    "bg_overview",
    "bg_business_model",
    "bg_market_growth",
    "bg_tech_team",
    "bg_tech_landscape",
    "bg_pain_points",
    "bg_roadmap",
    "bg_call_brief",
)

SPECIAL_OUTPUT_FIELDS: tuple[str, ...] = (
    "description",
    "shortDescription",
    "sourceUrls",
    "people",
    "signals",
)

SOURCE_PRIORITY = {
    "contact": (SourceType.WEBSITE, SourceType.LINKEDIN),
    "description": (SourceType.WEBSITE, SourceType.LINKEDIN),
    "technology": (SourceType.WEBSITE, SourceType.LINKEDIN),
    "industry": (SourceType.LINKEDIN, SourceType.WEBSITE),
    "employee_count": (SourceType.LINKEDIN, SourceType.WEBSITE),
    "people": (SourceType.LINKEDIN,),
    "recent_posts": (SourceType.LINKEDIN,),
    "signals": (SourceType.CAREERS, SourceType.NEWS),
}


def normalize_crawl_payload(
    raw_payload: Mapping[str, Any],
    *,
    source_type: SourceType,
) -> dict[str, Any]:
    """Return a cleaned copy of a raw crawl payload.

    The result preserves only data that was actually present. Empty strings,
    empty lists, and null-like values are removed. Unknown columns are moved
    to ``additionalFields`` when possible.
    """
    normalized: dict[str, Any] = {}
    additional_fields: dict[str, Any] = {}

    for key, value in raw_payload.items():
        normalized_key = _normalize_key(str(key))
        cleaned = _clean_value(value)
        if cleaned is None:
            continue

        if normalized_key == "additionalFields" and isinstance(cleaned, Mapping):
            additional_fields.update(cleaned)
            continue

        if normalized_key in CANONICAL_OUTPUT_FIELDS or normalized_key in SPECIAL_OUTPUT_FIELDS:
            normalized[normalized_key] = cleaned
            continue

        additional_fields[normalized_key] = cleaned

    if additional_fields:
        normalized["additionalFields"] = additional_fields
    else:
        normalized["additionalFields"] = {}

    return normalized


def merge_normalized_payloads(
    payloads: list[dict[str, Any]],
) -> dict[str, Any]:
    """Merge already-normalized payloads while keeping source provenance visible."""
    merged: dict[str, Any] = {}
    for payload in payloads:
        for key, value in payload.items():
            if key == "additionalFields":
                merged.setdefault("additionalFields", {})
                merged["additionalFields"].update(value or {})
                continue
            if key not in merged and value is not None:
                merged[key] = value
    merged.setdefault("additionalFields", {})
    return merged


def field_status_snapshot(payload: Mapping[str, Any]) -> dict[str, str]:
    """Describe whether each canonical field is present or still enrichable."""
    statuses: dict[str, str] = {}
    for field in CANONICAL_OUTPUT_FIELDS:
        value = payload.get(field)
        if _is_present(value):
            statuses[field] = "ENRICHED"
        else:
            statuses[field] = "PENDING_ENRICHMENT"
    return statuses


def _normalize_key(value: str) -> str:
    stripped = value.strip()
    if stripped in APOLLO_LISTS_ALIASES:
        return "apolloLists"
    return stripped.replace(" ", "_")


def _clean_value(value: Any) -> Any | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, Mapping):
        cleaned = {str(k): _clean_value(v) for k, v in value.items()}
        cleaned = {k: v for k, v in cleaned.items() if v is not None}
        return cleaned or None
    if isinstance(value, list):
        cleaned_list = [_clean_value(v) for v in value]
        cleaned_list = [v for v in cleaned_list if v is not None]
        return cleaned_list or None
    return value


def _is_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, list):
        return bool(value)
    if isinstance(value, dict):
        return bool(value)
    return True
