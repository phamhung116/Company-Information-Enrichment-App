---
name: "crawl-normalize-output"
description: "Normalize raw website, LinkedIn, and Apify crawl output into the Company Enrichment schema without inventing data. Use when preparing crawler output for merge, provenance, import round-trip, or enrichment analysis in the Company Enrichment Backend MVP."
---

# Crawl Normalize Output

Use this skill to turn raw crawl results into a stable company payload that fits the project schema.

## Core Rule

- Never invent, infer, or fill in data that is not present in the crawl result.
- Only normalize, map, deduplicate, and re-shape data that was actually crawled.
- Missing data must stay missing so it can be enriched later.

## What To Produce

- Canonical company fields when the source data supports them.
- `additionalFields` for known non-canonical CSV fields and unknown future columns.
- Provenance for every field that changes.
- Source-specific status for data that is absent, incomplete, or unavailable.

## Source Priority

Use these precedence rules when multiple sources provide the same field:

- Website first for contact, description, and technology data.
- LinkedIn first for industry, employee count, people, and recent posts.
- Careers and news only for signals.
- AI only for opportunity analysis and synthesized background fields.
- If the preferred source has no value, use the next eligible source.

## Output Contract

When normalizing, ensure the output:

- matches the project schema exactly;
- keeps `apolloLists;` normalized to `apolloLists`;
- preserves unknown columns in `additionalFields`;
- keeps empty `additionalFields` as `{}` when nothing extra exists;
- keeps `people`, `signals`, and `sourceUrls` separate from canonical company fields;
- keeps field absence explicit instead of fabricating default text.

## Normalization Steps

1. Read the raw crawl payload and identify which fields are present, missing, or malformed.
2. Normalize names, URLs, arrays, numbers, and enums only when the source value supports it.
3. Map canonical fields into the company schema.
4. Move non-canonical but useful columns into `additionalFields`.
5. Record provenance for every populated field.
6. Leave unsupported or uncertain values out of the canonical payload.
7. Mark the result as ready for merge or analysis only after it reflects the crawl data faithfully.

## Field Handling Notes

- Treat website and LinkedIn outputs as source evidence, not as truth to be completed.
- Use the CSV schema as a shape guide, not as a license to guess missing values.
- Normalize repeated values and remove empty strings, but do not synthesize replacements.
- Keep source-level differences visible so merge logic can apply precedence later.

## Good Fit

Use this skill when the task is to:

- normalize Apify LinkedIn output;
- normalize website crawl output;
- map crawl output into canonical company fields;
- preserve backend-only CSV fields;
- prepare data for merge, enrichment, or AI analysis.

