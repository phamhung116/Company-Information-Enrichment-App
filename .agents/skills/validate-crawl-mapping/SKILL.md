---
name: validate-crawl-mapping
description: Validate crawled or database-backed company records against the Company Enrichment schema, and recover missing data using LLM. Use when checking whether data mapped correctly, or when you need to trigger the automated LLM recovery flow to fill in missing canonical fields.
---

# Validate & Recover Crawl Mapping

Use this skill to check stored company records after crawl or normalization, and to guide the automated LLM recovery process for missing fields.
For company validation, use only data loaded from the application database. Do not validate against CSV exports, prototypes, or other secondary artifacts.

## Core Rule

- Do not invent missing values during validation or recovery.
- Validate only against the approved contract and the data that already exists.
- Report exact field-level mismatches, not vague quality judgments.

## Workflow (3 Steps)

1. **Database Snapshot:** Load the company snapshot from the application database.
2. **Diagnostic:** Run the validation script against the persisted snapshot to detect missing canonical fields, type errors, or enum violations.
3. **LLM Recovery:** If the Diagnostic step reports missing fields:
   - Identify the exact missing canonical fields.
   - Trigger the LLM recovery process, passing ONLY the missing fields list and the pre-processed raw data to the LLM.
   - Merge the LLM's output back into the record, preserving original data.

## LLM Recovery Rules (Critical)

When implementing or reviewing the LLM Recovery step, you MUST enforce these rules:

1. **Zero Hallucination:** Prompt the LLM strictly: "If the requested information does not exist in the provided text, you MUST return `null`. Do not guess, infer, or invent data."
2. **Pre-processing:** Never pass raw HTML directly to the LLM. The raw data must be cleaned and converted to Markdown (e.g., using `BeautifulSoup` + `markdownify` in Python) before the LLM call to save tokens and reduce noise.
3. **Schema Enforcement:** Always use the LLM provider's **Structured Outputs** feature (passing the JSON Schema / Pydantic model) to guarantee the LLM returns the exact JSON structure expected by the system.

## What To Check

- Canonical fields exist in the correct shape and location.
- `additionalFields` contains known noncanonical fields and unknown future columns.
- `apolloLists;` is normalized to `apolloLists`.
- `potentialFit` is an array, may be empty, and contains only allowed values.
- AI `budgetSignal` never uses `UNKNOWN`.
- `bgSummary` stays synthesized and within the contract limit.
- Round-trip fields such as `people`, `signals`, `sourceUrls`, and source provenance remain intact.

## Edge Cases To Grill

Use these cases before trusting the mapping:

- canonical field appears in `additionalFields` instead of `canonicalFields`;
- raw source key exists but disappears from both canonical and additional storage;
- `apolloLists;` survives instead of being normalized to `apolloLists`;
- `potentialFit` contains duplicates, unsupported enums, or a scalar instead of an array;
- AI `budgetSignal` is `UNKNOWN`, blank, or a free-text value;
- `bgSummary` exceeds 500 characters;
- a known additional field is recast into a fake typed column;
- unknown CSV columns vanish instead of round-tripping;
- imported count fields are recalculated instead of preserved;
- provenance is missing even though a value is present;
- empty `additionalFields` is not preserved as `{}`;
- a record looks “mostly mapped” but has one field silently dropped.

## Use The Script

Use `scripts/validate_company_snapshot.py --name "Company Name"` or `--company-id <uuid>` when you want deterministic checks over persisted database records. The script loads the company snapshot from the application database and reports:

- missing canonical keys;
- invalid enum values;
- type mismatches;
- incorrect `additionalFields` placement;
- AI/assessment contract violations;
- duplicate or unsupported opportunity values.
- mapped fields, missing canonical fields, and the reason each record fails.

Use `scripts/validate_crawl_mapping.py` only for local JSON or JSONL files that already came from the database or a trusted export path.
Prefer the database-backed script for company-specific checks, because it validates the persisted record directly and avoids drift from intermediate exports.

## Scope

This skill is for validation only. If the data is wrong, fix the mapping or storage code separately.
