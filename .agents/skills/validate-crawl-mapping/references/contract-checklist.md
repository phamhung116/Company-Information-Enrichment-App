# Contract Checklist

Use this checklist when validating stored crawl output against the project contract.

## Canonical payload

- `canonicalFields` contains only approved canonical keys.
- Missing scalar canonical values are `null`.
- `potentialFit` is an array and may be empty.
- No value is fabricated from unrelated fields.

## Additional fields

- Known extra CSV fields remain in `additionalFields`.
- Unknown future columns remain in `additionalFields` under their original names.
- `additionalFields` is `{}` when nothing extra exists.
- `apolloLists;` becomes `apolloLists`.

## Assessment and AI

- `opportunityTypes`/`potentialFit` contains only allowed enum values.
- Duplicate opportunity values fail validation.
- AI `budgetSignal` does not use `UNKNOWN`.
- `bgSummary` is synthesized and stays within contract limits.

## Provenance

- Stored values keep their origin and source-attempt reference.
- Later steps do not erase raw evidence.
- Imported values are not silently recalculated.

## Grill Cases

- A field is present in raw source data but missing from both canonical and additional storage.
- A canonical value is placed only in `additionalFields`.
- A known additional field is silently converted into a typed column.
- Unknown headers disappear rather than round-tripping.
- `apolloLists;` is not normalized.
- `potentialFit` is scalar, duplicated, or contains invalid enum values.
- `budgetSignal` is not one of the allowed contract values.
- `bgSummary` is too long or copied verbatim from the source.
