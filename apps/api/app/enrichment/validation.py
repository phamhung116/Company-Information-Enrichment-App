"""Post-merge validation helpers for crawl recovery.

This module implements the runtime counterpart of the validate-crawl-mapping
workflow: inspect merged company state, identify missing or malformed canonical
fields, and surface a compact recovery plan for LLM recovery.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from app.enrichment.merge import _CANONICAL_COLUMNS
from app.models.tables import Company

_FINANCIAL_FIELDS = (
    "annual_revenue_usd",
    "total_funding",
    "latest_funding_round",
    "latest_funding_amount",
    "last_raised_at",
)


@dataclass(frozen=True)
class ValidationIssue:
    field_name: str
    issue_type: str
    detail: str


@dataclass(frozen=True)
class CrawlValidationResult:
    missing_fields: list[str] = field(default_factory=list)
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def needs_recovery(self) -> bool:
        return bool(self.missing_fields or self.issues)


def validate_company_for_recovery(company: Company) -> CrawlValidationResult:
    """Inspect merged company state and return recovery-relevant issues.

    The validator is intentionally conservative. It only flags fields that are
    clearly missing, malformed, or misplaced into additional_fields.
    """
    missing_fields: list[str] = []
    issues: list[ValidationIssue] = []

    for field_name in _CANONICAL_COLUMNS:
        value = getattr(company, field_name, None)
        if _is_missing(value):
            missing_fields.append(field_name)
            continue
        if not _is_expected_type(field_name, value):
            issues.append(
                ValidationIssue(
                    field_name=field_name,
                    issue_type="TYPE_MISMATCH",
                    detail=(
                        f"Expected {_expected_type_label(field_name)}, "
                        f"got {type(value).__name__}."
                    ),
                )
            )

    additional_fields = company.additional_fields or {}
    for key, value in additional_fields.items():
        normalized_key = _normalize_additional_key(str(key))
        if normalized_key in _CANONICAL_COLUMNS and not _is_missing(value):
            issues.append(
                ValidationIssue(
                    field_name=normalized_key,
                    issue_type="MISPLACED_CANONICAL",
                    detail=f"Canonical field '{normalized_key}' is stored in additional_fields.",
                )
            )

    return CrawlValidationResult(missing_fields=missing_fields, issues=issues)


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return False


def _is_expected_type(field_name: str, value: Any) -> bool:
    if value is None:
        return True
    if field_name in _FINANCIAL_FIELDS:
        if field_name == "last_raised_at":
            return isinstance(value, date)
        if field_name == "latest_funding_round":
            return isinstance(value, str)
        return isinstance(value, Decimal)
    if field_name in {"employee_count", "founded_year", "retail_locations", "fit_score"}:
        return isinstance(value, int) and not isinstance(value, bool)
    if field_name in {
        "keywords",
        "technologies",
        "sic_codes",
        "naics_codes",
        "potential_fit",
        "tech_stack",
    }:
        return isinstance(value, list)
    return isinstance(value, str) or field_name in {
        "annual_revenue_usd",
        "total_funding",
        "latest_funding_amount",
    }


def _expected_type_label(field_name: str) -> str:
    if field_name in _FINANCIAL_FIELDS:
        if field_name == "last_raised_at":
            return "date"
        if field_name == "latest_funding_round":
            return "string"
        return "decimal"
    if field_name in {"employee_count", "founded_year", "retail_locations", "fit_score"}:
        return "integer"
    if field_name in {
        "keywords",
        "technologies",
        "sic_codes",
        "naics_codes",
        "potential_fit",
        "tech_stack",
    }:
        return "list"
    return "string"


def _normalize_additional_key(value: str) -> str:
    stripped = value.strip()
    if stripped.endswith(";"):
        stripped = stripped[:-1]
    camel_to_snake = []
    for char in stripped:
        if char.isupper():
            camel_to_snake.append("_")
            camel_to_snake.append(char.lower())
        else:
            camel_to_snake.append(char)
    normalized = "".join(camel_to_snake).replace("__", "_").strip("_")
    return normalized
