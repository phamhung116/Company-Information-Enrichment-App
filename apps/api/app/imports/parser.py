import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.api.errors import AppProblem
from app.companies.identity import (
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website_domain,
)
from app.infrastructure.settings import get_settings
from app.models.enums import BudgetSignal, ImportRowClassification

REQUIRED_HEADERS = {"name", "website", "linkedin"}
HEADER_ALIASES = {"apolloLists;": "apolloLists"}

CANONICAL_HEADERS = {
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
    "employeeCount",
    "industry",
    "foundedYear",
    "companyPhone",
    "keywords",
    "technologies",
    "sicCodes",
    "naicsCodes",
    "retailLocations",
    "annualRevenueUsd",
    "totalFunding",
    "latestFundingRound",
    "latestFundingAmount",
    "lastRaisedAt",
    "parentCompanyName",
    "fitScore",
    "companyStage",
    "budgetSignal",
    "potentialFit",
    "techStack",
    "enrichmentStatus",
    "enrichedAt",
    "manuallyEdited",
    "bgSummary",
    "bgOverview",
    "bgBusinessModel",
    "bgMarketGrowth",
    "bgTechTeam",
    "bgTechLandscape",
    "bgPainPoints",
    "bgRoadmap",
    "bantTimeline",
    "budgetEvidence",
    "fitNote",
    "bgCallBrief",
    "sourceUrls",
    "people",
    "signals",
}

INTEGER_FIELDS = {"employeeCount", "foundedYear", "retailLocations", "fitScore"}
DECIMAL_FIELDS = {"annualRevenueUsd", "totalFunding", "latestFundingAmount"}
LIST_FIELDS = {"keywords", "technologies", "sicCodes", "naicsCodes", "potentialFit", "techStack"}
DATE_FIELDS = {"lastRaisedAt"}
DATETIME_FIELDS = {"enrichedAt"}
BOOLEAN_FIELDS = {"manuallyEdited"}


@dataclass
class ParsedRow:
    row_number: int
    classification: ImportRowClassification
    raw_values: dict[str, str]
    canonical_values: dict[str, Any]
    additional_fields: dict[str, str]
    reason_code: str | None = None
    reason_detail: str | None = None
    normalized_name: str | None = None
    normalized_website_domain: str | None = None
    normalized_linkedin_url: str | None = None


@dataclass
class ParsedCsv:
    header_map: dict[str, str]
    rows: list[ParsedRow]


def _bad_file(code: str, detail: str, *, status: int = 400) -> AppProblem:
    return AppProblem(status, code, "Invalid CSV", detail)


def _parse_integer(field: str, value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an integer") from exc
    if field in {"employeeCount", "retailLocations"} and parsed < 0:
        raise ValueError(f"{field} must not be negative")
    if field == "fitScore" and not 0 <= parsed <= 100:
        raise ValueError("fitScore must be between 0 and 100")
    return parsed


def _parse_decimal(field: str, value: str) -> float:
    try:
        parsed = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if parsed < 0:
        raise ValueError(f"{field} must not be negative")
    return float(parsed)


def _parse_list(value: str) -> list[str]:
    return list(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))


def _parse_typed(field: str, value: str) -> Any:
    if value == "":
        return None
    if field in INTEGER_FIELDS:
        return _parse_integer(field, value)
    if field in DECIMAL_FIELDS:
        return _parse_decimal(field, value)
    if field in LIST_FIELDS:
        return _parse_list(value)
    if field in DATE_FIELDS:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError as exc:
            raise ValueError(f"{field} must be an ISO date") from exc
    if field in DATETIME_FIELDS:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat()
        except ValueError as exc:
            raise ValueError(f"{field} must be an ISO date-time") from exc
    if field in BOOLEAN_FIELDS:
        normalized = value.casefold()
        if normalized in {"true", "1", "yes"}:
            return True
        if normalized in {"false", "0", "no"}:
            return False
        raise ValueError(f"{field} must be a boolean")
    if field == "budgetSignal":
        normalized = value.upper()
        if normalized not in {member.value for member in BudgetSignal}:
            raise ValueError("budgetSignal must be HIGH, MEDIUM, LOW, or UNKNOWN")
        return normalized
    return value


def parse_csv(content: bytes) -> ParsedCsv:
    settings = get_settings()
    if len(content) > settings.csv_max_bytes:
        raise _bad_file("CSV_TOO_LARGE", "The CSV exceeds the configured file-size limit.")
    if b"\x00" in content:
        raise _bad_file("CSV_UNREADABLE", "The CSV contains unsupported null bytes.")
    try:
        text = content.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise _bad_file("CSV_ENCODING_INVALID", "The CSV must be valid UTF-8.") from exc

    try:
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        if not reader.fieldnames:
            raise _bad_file("CSV_HEADERS_MISSING", "The CSV must contain a header row.", status=422)
        original_headers = [header.strip() for header in reader.fieldnames]
        normalized_headers = [HEADER_ALIASES.get(header, header) for header in original_headers]
        if len(normalized_headers) > settings.csv_max_columns:
            raise _bad_file("CSV_TOO_MANY_COLUMNS", "The CSV exceeds the column limit.", status=422)
        if any(not header for header in normalized_headers):
            raise _bad_file("CSV_HEADER_INVALID", "CSV headers must not be blank.", status=422)
        if len(set(normalized_headers)) != len(normalized_headers):
            raise _bad_file(
                "CSV_HEADER_DUPLICATE",
                "CSV headers collide after normalization.",
                status=422,
            )
        missing = sorted(REQUIRED_HEADERS - set(normalized_headers))
        if missing:
            raise _bad_file(
                "CSV_REQUIRED_HEADERS_MISSING",
                f"Missing required headers: {', '.join(missing)}.",
                status=422,
            )

        header_map = dict(zip(original_headers, normalized_headers, strict=True))
        rows: list[ParsedRow] = []
        for row_number, source_row in enumerate(reader, start=2):
            if len(rows) >= settings.csv_max_rows:
                raise _bad_file("CSV_TOO_MANY_ROWS", "The CSV exceeds the row limit.", status=422)
            if None in source_row:
                rows.append(
                    ParsedRow(
                        row_number=row_number,
                        classification=ImportRowClassification.INVALID,
                        raw_values={},
                        canonical_values={},
                        additional_fields={},
                        reason_code="ROW_COLUMN_COUNT",
                        reason_detail="The row has more values than headers.",
                    )
                )
                continue

            raw_values = {
                header_map[original.strip()]: (source_row.get(original) or "")
                for original in reader.fieldnames
            }
            canonical_values: dict[str, Any] = {}
            additional_fields: dict[str, str] = {}
            try:
                for field, value in raw_values.items():
                    if field in CANONICAL_HEADERS:
                        canonical_values[field] = _parse_typed(field, value)
                    else:
                        additional_fields[field] = value

                name = str(canonical_values.get("name") or "").strip()
                if not name:
                    raise ValueError("name must not be blank")
                website = canonical_values.get("website")
                linkedin = canonical_values.get("linkedin")
                normalized_name = normalize_company_name(name)
                normalized_website = normalize_website_domain(website)
                normalized_linkedin = normalize_linkedin_url(linkedin)
            except (ValueError, AppProblem) as exc:
                detail = exc.detail if isinstance(exc, AppProblem) else str(exc)
                rows.append(
                    ParsedRow(
                        row_number=row_number,
                        classification=ImportRowClassification.INVALID,
                        raw_values=raw_values,
                        canonical_values=canonical_values,
                        additional_fields=additional_fields,
                        reason_code="ROW_VALIDATION_FAILED",
                        reason_detail=detail,
                    )
                )
                continue

            rows.append(
                ParsedRow(
                    row_number=row_number,
                    classification=ImportRowClassification.VALID,
                    raw_values=raw_values,
                    canonical_values=canonical_values,
                    additional_fields=additional_fields,
                    normalized_name=normalized_name,
                    normalized_website_domain=normalized_website,
                    normalized_linkedin_url=normalized_linkedin,
                )
            )
        return ParsedCsv(header_map=header_map, rows=rows)
    except csv.Error as exc:
        raise _bad_file("CSV_UNREADABLE", "The uploaded file is not parseable CSV.") from exc
