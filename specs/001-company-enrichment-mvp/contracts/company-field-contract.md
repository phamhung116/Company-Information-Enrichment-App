# Company Field Representation Contract

## Boundary

Fields explicitly grouped in RFP Section 3 are canonical. They receive typed database and API representation. Reference CSV columns outside those groups and unknown future headers are backend-only additional data stored under `additionalFields`.

The backend guarantees storage and round-trip retrieval of additional CSV fields. Rendering these fields in a frontend is outside the MVP scope. Company Detail frontend and an Additional Information UI are not implementation dependencies or tasks.

## Canonical RFP Section 3 representation

All scalar canonical keys are present in `canonicalFields`; unavailable values are `null`. Collections are arrays when known and may be `null` when not yet determined, except `potentialFit`, which is the required assessment opportunity array and may validly be empty.

| RFP group | API keys | Persistence |
|---|---|---|
| Identity/contact | `name`, `website`, `linkedin`, `facebook`, `twitter`, `companyPhone`, `street`, `city`, `state`, `country`, `postcode` | typed `companies` columns |
| Size/classification | `industry`, `employeeCount`, `foundedYear`, `sicCodes`, `naicsCodes`, `keywords`, `technologies`, `parentCompanyName`, `retailLocations` | typed columns/arrays |
| Financial | `annualRevenueUsd`, `totalFunding`, `latestFundingRound`, `latestFundingAmount`, `lastRaisedAt` | typed columns |
| AI assessment | `fitScore`, `companyStage`, `budgetSignal`, `potentialFit`, `techStack`, `bantTimeline`, `budgetEvidence`, `fitNote` | promoted assessment projection |
| Synthesized context | `bgSummary`, `bgOverview`, `bgBusinessModel`, `bgMarketGrowth`, `bgTechTeam`, `bgTechLandscape`, `bgPainPoints`, `bgRoadmap`, `bgCallBrief` | promoted assessment projection |
| Relationships | `sourceUrls`, `people`, `signals`; `sources` carries source state/details | normalized relationships |
| Operations | `enrichmentStatus`, `enrichedAt`, `manuallyEdited`, `activeAssessmentId`, `assessmentVersion`, `analysisAttemptId` | company/assessment audit fields |

### Budget and opportunity rules

- All AI assessment and synthesized-context values are provider results driven by the job's captured
  business prompt and collected evidence. The application does not calculate hidden scores, select
  fixed opportunities/budget levels, or substitute fixed assessment text. Schema rules below validate
  shape, vocabulary, uncertainty semantics, and references to supplied evidence; they do not define
  scoring criteria or fixed business conclusions.
- Imported/database `budgetSignal`: `HIGH | MEDIUM | LOW | UNKNOWN`, with origin `IMPORTED`.
- Structured AI `budgetSignal`: `HIGH | MEDIUM | LOW | UNKNOWN`, with origin `AI`; UNKNOWN means
  insufficient collected evidence and does not fail schema validation.
- `opportunityTypes`/`potentialFit` is required, unique, and may be `[]`, meaning no suitable opportunity. Non-empty values are limited to `STAFF_AUG`, `AI_PLATFORM`, `PROJECT_BASED`, and `SOLUTION_PARTNER`. `NO_FIT` is not valid.
- Empty opportunity arrays do not trigger AI retry; structure, unsupported enum, duplicates, or other contract violations do.
- `background.summary` is a synthesized evidence summary, not a raw source copy, and is limited to
  500 characters. Unsupported optional context remains null.

## Additional CSV fields

The known noncanonical reference keys are:

- `id` (source-file identifier, distinct from backend UUID)
- `shortDescription`
- `peopleCount`
- `signalCount`
- `apolloRecordId`
- `apolloAccountId`
- `apolloAccountStage`
- `apolloAccountOwner`
- `apolloLists`

Rules:

1. Input header `apolloLists;` is normalized to the single output key `apolloLists`; the typo form is never exposed.
2. Supplied known additional fields round-trip with their values unchanged except the header normalization.
3. Unknown future headers round-trip under their original header names without schema-specific database fields.
4. No additional fields is valid and returns `additionalFields: {}`.
5. `peopleCount` and `signalCount` are imported values and are not recalculated.
6. Apollo values are passive imported data and never trigger Apollo API integration.
7. `shortDescription` remains a generic additional field, but it is the explicit exception required
   by FR-013/FR-033: Website may populate it and wins precedence; LinkedIn may fill it only when
   Website has no value. Its origin and source-attempt provenance are retained. This does not create
   a dedicated UI field.

## AI output-to-storage/API mapping

The full authoritative table is in `data-model.md`. Required contract examples are:

| AI field | Assessment | Company Detail API |
|---|---|---|
| `opportunityTypes` | `opportunity_types` | `canonicalFields.potentialFit` |
| `budgetSignal` | `budget_signal` | `canonicalFields.budgetSignal` plus AI origin |
| `callBrief` | `call_brief` | `canonicalFields.bgCallBrief` |
| `background.summary` | `bg_summary` | `canonicalFields.bgSummary` |
| remaining `background.*` | corresponding `bg_*` columns | corresponding `canonicalFields.bg*` fields |
| valid attempt/version | `analysis_attempt_id`, `assessment_version` | `analysisAttemptId`, `assessmentVersion`, `activeAssessmentId` |
| `fieldEvidence[]` | `field_evidence` JSONB | `opportunityAssessment.fieldEvidence`; source references resolve through `sources[].id` |

## Required contract tests

- Canonical Section 3 fields have explicit storage and API representation.
- Known additional fields round-trip without loss.
- Unknown future headers round-trip without schema changes.
- Empty additional fields return `{}`.
- `apolloLists;` imports and returns as `apolloLists`.
- Imported `UNKNOWN` budget persists with imported origin; AI `UNKNOWN` persists with AI origin and
  requires UNKNOWN field evidence with no source references and zero confidence.
- Empty `opportunityTypes` passes; duplicates and unsupported values fail.

AC-023 and AC-024 are covered by backend contract and round-trip tests; frontend rendering is explicitly outside the MVP scope.
