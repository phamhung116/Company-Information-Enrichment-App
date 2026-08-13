#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ALLOWED_OPPORTUNITIES = {"STAFF_AUG", "AI_PLATFORM", "PROJECT_BASED", "SOLUTION_PARTNER"}
ALLOWED_BUDGET_SIGNALS = {"HIGH", "MEDIUM", "LOW"}
CANONICAL_FIELDS = {
    "name",
    "website",
    "linkedin",
    "facebook",
    "twitter",
    "companyPhone",
    "street",
    "city",
    "state",
    "country",
    "postcode",
    "industry",
    "employeeCount",
    "foundedYear",
    "sicCodes",
    "naicsCodes",
    "keywords",
    "technologies",
    "parentCompanyName",
    "retailLocations",
    "annualRevenueUsd",
    "totalFunding",
    "latestFundingRound",
    "latestFundingAmount",
    "lastRaisedAt",
    "fitScore",
    "companyStage",
    "budgetSignal",
    "potentialFit",
    "techStack",
    "bantTimeline",
    "budgetEvidence",
    "fitNote",
    "bgSummary",
    "bgOverview",
    "bgBusinessModel",
    "bgMarketGrowth",
    "bgTechTeam",
    "bgTechLandscape",
    "bgPainPoints",
    "bgRoadmap",
    "bgCallBrief",
    "sourceUrls",
    "people",
    "signals",
    "enrichmentStatus",
    "enrichedAt",
    "manuallyEdited",
    "activeAssessmentId",
    "assessmentVersion",
    "analysisAttemptId",
}
KNOWN_ADDITIONAL_FIELDS = {
    "id",
    "shortDescription",
    "peopleCount",
    "signalCount",
    "apolloRecordId",
    "apolloAccountId",
    "apolloAccountStage",
    "apolloAccountOwner",
    "apolloLists",
}
EXPECTED_NULLABLE_ARRAYS = {"sicCodes", "naicsCodes", "keywords", "technologies", "retailLocations", "sourceUrls", "people", "signals", "potentialFit", "techStack"}
EXPECTED_SCALAR_STRING_FIELDS = {"name", "website", "linkedin", "facebook", "twitter", "companyPhone", "street", "city", "state", "country", "postcode", "industry", "parentCompanyName", "latestFundingRound", "companyStage", "budgetSignal", "budgetEvidence", "fitNote", "bgSummary", "bgOverview", "bgBusinessModel", "bgMarketGrowth", "bgTechTeam", "bgTechLandscape", "bgPainPoints", "bgRoadmap", "bgCallBrief", "enrichmentStatus", "enrichedAt", "activeAssessmentId", "assessmentVersion", "analysisAttemptId"}


def load_records(path: Path):
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".jsonl", ".ndjson"}:
        for line in text.splitlines():
            line = line.strip()
            if line:
                yield json.loads(line)
        return
    data = json.loads(text)
    if isinstance(data, list):
        yield from data
    else:
        yield data


def get(obj, *keys):
    for key in keys:
        if isinstance(obj, dict) and key in obj:
            obj = obj[key]
        else:
            return None
    return obj


def validate_record(record, index):
    errors = []
    canonical = record.get("canonicalFields", {})
    additional = record.get("additionalFields", {})
    raw_values = record.get("rawValues") or record.get("raw_values") or {}

    if not isinstance(canonical, dict):
        errors.append(("canonicalFields", "must be an object"))
        canonical = {}
    if not isinstance(additional, dict):
        errors.append(("additionalFields", "must be an object"))
        additional = {}
    if raw_values and not isinstance(raw_values, dict):
        errors.append(("rawValues", "must be an object when present"))
        raw_values = {}

    mapped_fields = []
    missing_canonical_fields = []
    misplaced_fields = []
    invalid_fields = []

    for field in sorted(CANONICAL_FIELDS):
        value = canonical.get(field)
        if value is not None:
            mapped_fields.append(field)

    for field in sorted(additional.keys()):
        if field not in KNOWN_ADDITIONAL_FIELDS:
            mapped_fields.append(f"additionalFields.{field}")
        else:
            mapped_fields.append(f"additionalFields.{field}")
        if field in CANONICAL_FIELDS:
            misplaced_fields.append(field)

    for field in sorted(raw_values.keys()):
        if field in CANONICAL_FIELDS and canonical.get(field) is None and field not in additional:
            missing_canonical_fields.append(field)
            invalid_fields.append((field, "present in raw values but not mapped to canonicalFields"))
        if field in KNOWN_ADDITIONAL_FIELDS and field not in additional:
            invalid_fields.append((field, "present in raw values but not preserved in additionalFields"))

    potential_fit = canonical.get("potentialFit")
    if potential_fit is not None:
        if not isinstance(potential_fit, list):
            errors.append(("canonicalFields.potentialFit", "must be an array or null"))
        else:
            seen = set()
            for value in potential_fit:
                if value not in ALLOWED_OPPORTUNITIES:
                    errors.append(("canonicalFields.potentialFit", f"unsupported value {value!r}"))
                if value in seen:
                    errors.append(("canonicalFields.potentialFit", f"duplicate value {value!r}"))
                seen.add(value)

    budget_signal = canonical.get("budgetSignal")
    if budget_signal == "UNKNOWN":
        errors.append(("canonicalFields.budgetSignal", "AI budgetSignal must not be UNKNOWN"))
    elif budget_signal is not None and budget_signal not in ALLOWED_BUDGET_SIGNALS:
        errors.append(("canonicalFields.budgetSignal", f"unsupported value {budget_signal!r}"))

    if "bgSummary" in canonical and isinstance(canonical["bgSummary"], str) and len(canonical["bgSummary"]) > 500:
        errors.append(("canonicalFields.bgSummary", "must be 500 characters or fewer"))

    if "apolloLists;" in additional or "apolloLists;" in raw_values:
        errors.append(("additionalFields.apolloLists;", "must be normalized to apolloLists"))
    if "apolloLists" in additional and "apolloLists;" in raw_values:
        mapped_fields.append("additionalFields.apolloLists")

    for field in misplaced_fields:
        errors.append((f"canonicalFields.{field}", "field exists in additionalFields and should be canonical only"))

    return {
        "mapped_fields": sorted(set(mapped_fields)),
        "missing_canonical_fields": sorted(set(missing_canonical_fields)),
        "misplaced_fields": sorted(set(misplaced_fields)),
        "invalid_fields": invalid_fields,
        "errors": errors,
    }


def render_text(report):
    lines = []
    lines.append(f"record {report['index']}: {'FAIL' if report['errors'] else 'PASS'}")
    if report["mapped_fields"]:
        lines.append("  mapped_fields:")
        for item in report["mapped_fields"]:
            lines.append(f"    - {item}")
    if report["missing_canonical_fields"]:
        lines.append("  missing_canonical_fields:")
        for item in report["missing_canonical_fields"]:
            lines.append(f"    - {item}")
    if report["misplaced_fields"]:
        lines.append("  misplaced_fields:")
        for item in report["misplaced_fields"]:
            lines.append(f"    - {item}")
    if report["invalid_fields"]:
        lines.append("  unmapped_or_invalid_sources:")
        for field, reason in report["invalid_fields"]:
            lines.append(f"    - {field}: {reason}")
    if report["errors"]:
        lines.append("  errors:")
        for field, message in report["errors"]:
            lines.append(f"    - {field}: {message}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate crawl mapping against the Company Enrichment schema.")
    parser.add_argument("path", help="JSON or JSONL file containing one or more records")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Output format")
    args = parser.parse_args(argv)

    path = Path(args.path)
    if not path.exists():
        print(f"ERROR: file not found: {path}", file=sys.stderr)
        return 2

    total = 0
    failed = 0
    reports = []
    for idx, record in enumerate(load_records(path), start=1):
        total += 1
        report = validate_record(record, idx)
        report["index"] = idx
        reports.append(report)
        if report["errors"]:
            failed += 1
        if args.format == "text":
            print(render_text(report))
        else:
            print(json.dumps(report, ensure_ascii=True))

    if args.format == "text":
        print(f"summary: {total - failed} passed, {failed} failed, {total} total")
    else:
        print(json.dumps({"summary": {"passed": total - failed, "failed": failed, "total": total}, "reports": reports}, ensure_ascii=True))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
