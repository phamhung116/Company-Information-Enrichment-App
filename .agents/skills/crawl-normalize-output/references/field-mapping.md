# Field Mapping Notes

This reference captures the project-specific normalization rules for crawl output.

## Canonical vs Additional

- Canonical fields are the explicit company schema fields in `specs/001-company-enrichment-mvp/spec.md`.
- Known CSV-only and future fields must go to `additionalFields`.

## Special Cases

- `apolloLists;` -> `apolloLists`
- Empty `additionalFields` is valid and should remain `{}`.
- `shortDescription` is a backend-only enrichment exception and should not be invented from unrelated fields.

## Source Bias

- Website: contact, description, technology.
- LinkedIn: industry, employee count, people, recent posts.
- Careers/news: signals only.
- AI: analysis and synthesized background only.

## Non-Negotiables

- Do not fabricate missing values.
- Do not promote uncertain values into canonical fields.
- Do not lose provenance when moving data from raw output to normalized output.

