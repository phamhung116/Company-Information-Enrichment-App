# Data Model: Company Enrichment Backend MVP

**Feature**: `001-company-enrichment-mvp`  
**Updated**: 2026-08-10

## Conventions

- PostgreSQL UUID primary keys, `timestamptz` timestamps, snake_case persistence names, and camelCase API names.
- All company and prompt records belong to one shared workspace; no company or prompt `user_id` ownership column exists.
- Source attempts, AI attempts, prompt versions, source snapshots, and assessments are immutable audit
  records. Jobs never reopen for source work; only the documented FAILED → DONE resolution after a
  valid manual AI-only attempt may update a terminal job status.
- Secrets, cookies, tokens, provider credentials, prompts, and raw HTML are never written to logs. Provider secrets are not stored in these tables.
- Source success is `COMPLETED`; overall job/company success is `DONE`. Provider `SUCCEEDED` or legacy `DONE` source terms map to `COMPLETED` at the adapter boundary.

## Relationship Overview

```text
User 1---* Session
Company 1---* EnrichmentJob
EnrichmentJob 0..1---* EnrichmentJob (parent -> source-retry children)
EnrichmentJob 1---* JobSourceInput *---1 SourceAttempt
EnrichmentJob 1---* AnalysisAttempt 0..1---1 OpportunityAssessment
Company 1---* SourceAttempt 1---* FieldProvenance
Company 1---* OpportunityAssessment
Company 0..1---1 OpportunityAssessment (active assessment pointer)
PromptConfiguration 1---* EnrichmentJob (captured version and content)
Import 1---* ImportRow 0..1---1 Company
Company 1---* Contact
Company 1---* Signal
```

## Users and Sessions

### `users`

| Column | Type / constraint |
|---|---|
| `id` | UUID PK |
| `email` | case-insensitive unique text |
| `password_hash` | required text; never returned or logged |
| `created_at`, `updated_at` | timestamps |

### `sessions`

| Column | Type / constraint |
|---|---|
| `id` | UUID PK; opaque identifier |
| `user_id` | FK `users.id` |
| `token_hash` | unique hash of the opaque client token |
| `expires_at`, `revoked_at` | timestamps |
| `created_at` | timestamp |

## Companies

### `companies`

Canonical RFP Section 3 fields use typed columns. `additional_fields` stores every other supplied CSV value.

| Group | Columns / rules |
|---|---|
| Identity/contact | `name` required; `website`, `linkedin`, `facebook`, `twitter`, `street`, `city`, `state`, `country`, `postcode`, `company_phone` nullable |
| Normalized identity | `normalized_name` required; `normalized_website_domain`, `normalized_linkedin_url` nullable |
| Classification/size | `industry`, `employee_count`, `founded_year`, `sic_codes[]`, `naics_codes[]`, `keywords[]`, `technologies[]`, `parent_company_name`, `retail_locations` |
| Financial | `annual_revenue_usd`, `total_funding`, `latest_funding_round`, `latest_funding_amount`, `last_raised_at` |
| AI/canonical | `fit_score`, `company_stage`, `budget_signal`, `potential_fit[]`, `tech_stack[]`, `bant_timeline`, `budget_evidence`, `fit_note` |
| Background | `bg_summary`, `bg_overview`, `bg_business_model`, `bg_market_growth`, `bg_tech_team`, `bg_tech_landscape`, `bg_pain_points`, `bg_roadmap`, `bg_call_brief` |
| Operations | `enrichment_status`, `enriched_at`, `manually_edited`, `active_assessment_id`, timestamps |
| Flexible import | `additional_fields jsonb NOT NULL DEFAULT '{}'` |
| Crawl configuration | `source_targets jsonb NOT NULL DEFAULT '{}'` for explicit Careers/News overrides |

Constraints:

- `enrichment_status`: `PENDING | ENRICHING | DONE | FAILED`.
- `budget_signal`: nullable `HIGH | MEDIUM | LOW | UNKNOWN`. `budget_signal_origin` is nullable
  `IMPORTED | AI`; AI UNKNOWN means insufficient collected evidence.
- `potential_fit` stores the promoted assessment's unique `opportunityTypes`; it may be an empty array.
- `additional_fields` is a JSON object and may be empty. Known keys include `id`, `shortDescription`, `peopleCount`, `signalCount`, `apolloRecordId`, `apolloAccountId`, `apolloAccountStage`, `apolloAccountOwner`, and `apolloLists`. Import normalizes header `apolloLists;` to `apolloLists`; unknown future headers are retained unchanged.
- `additional_fields.shortDescription` is the one explicit enrichment exception: Website may populate
  it and has precedence; LinkedIn fills it only if Website has no value. Provenance records the
  winning source attempt even though the field remains in generic storage.
- The Company Detail API returns canonical typed fields plus the complete `additionalFields` object. No frontend rendering requirement follows from this storage contract.
- `source_targets` is a JSON object distinct from imported data. Explicit `careers` and `news` keys
  may contain a validated public URL or JSON null. Effective Website/LinkedIn targets come from their
  canonical columns; absent Careers/News overrides resolve to the prototype defaults derived from the
  current website and company name. A saved null intentionally disables that derived target.

### Duplicate invariants

Service lookup order is normalized website domain, normalized LinkedIn company URL, then normalized name. Unique partial indexes protect non-null website and LinkedIn identities plus normalized name against races. Manual conflicts return the existing company reference; import conflicts remain reported and create no record. No merge occurs.

## Imports

### `imports`

| Column | Type / constraint |
|---|---|
| `id`, `created_by_user_id` | UUID PK / audit FK |
| `status` | `PREVIEWED | CONFIRMED | CANCELLED` |
| `original_filename`, `header_map` | safe metadata / JSON object |
| `created_at`, `confirmed_at` | timestamps |

### `import_rows`

| Column | Type / constraint |
|---|---|
| `id`, `import_id` | UUID PK / FK |
| `row_number` | positive integer unique per import |
| `classification` | `VALID | INVALID | DUPLICATE` |
| `raw_values` | JSON object preserving parsed headers/values |
| `canonical_values` | JSON object of mapped typed fields |
| `additional_fields` | JSON object including known extras and unknown future headers; may be `{}` |
| `reason_code`, `reason_detail` | nullable safe diagnostics |
| `existing_company_id`, `created_company_id` | nullable references |

Confirmation locks the preview, rechecks duplicate invariants, creates only still-valid rows, and leaves imported companies `PENDING`.

## Prompt Foundation

### Immutable system default

The system-default prompt content is a version-controlled immutable resource, not a mutable row. Initial startup seeds prompt version 1 from that resource if no prompt exists.

### `prompt_configurations`

| Column | Type / constraint |
|---|---|
| `id` | UUID PK |
| `version` | monotonically increasing unique integer |
| `content` | required non-empty text |
| `is_active` | one active row enforced transactionally |
| `origin` | `SYSTEM_SEED | USER_EDIT | SYSTEM_RESET_COPY` |
| `created_by_user_id`, `created_at` | audit FK / timestamp |

Foundation provides repository/history access, active resolution, initial seed, and job snapshot creation. Reset never mutates the immutable resource or an old version; it creates a new active `SYSTEM_RESET_COPY` version.

## Enrichment State Model

### `enrichment_jobs`

| Column | Type / constraint |
|---|---|
| `id`, `company_id` | UUID PK / FK |
| `job_type` | `INITIAL | SOURCE_RETRY | AI_RETRY` |
| `parent_job_id` | nullable self-FK; required for `SOURCE_RETRY` and `AI_RETRY` |
| `status` | `PENDING | ENRICHING | DONE | FAILED` |
| `selected_retry_sources` | source-type array; empty for INITIAL, non-empty changed-target or latest-FAILED subset for SOURCE_RETRY |
| `retry_reason` | nullable safe text |
| `baseline_assessment_id` | nullable FK to assessment active when the job was created |
| `prompt_configuration_id`, `prompt_version`, `prompt_snapshot` | required immutable captured prompt |
| `failure_code`, `failure_detail` | nullable non-secret diagnostics |
| `created_by_user_id`, `created_at`, `started_at`, `finished_at` | audit/timing |

### Exact job transitions

```text
INITIAL:       PENDING -> ENRICHING -> DONE | FAILED
SOURCE_RETRY:  PENDING -> ENRICHING -> DONE | FAILED
AI_RETRY:      PENDING -> ENRICHING -> DONE | FAILED
AI recovery:   FAILED  -> DONE (valid MANUAL_AI_RETRY only; no source work or ENRICHING transition)
```

A source retry creates a new child job and never changes the original terminal job. The sole terminal-status exception is FAILED → DONE after a valid manual AI-only attempt on that same job; prior attempts/snapshots remain immutable and the job is not reopened for source work. A job may be `DONE` while optional source attempts are `FAILED` when at least one attempted source is `COMPLETED`, AI analysis is `COMPLETED`, and the structured output is valid. A name-only initial job, or a job in which no source completes, is `FAILED`. Invalid AI after its automatic retry limit makes the relevant job `FAILED`.

For a source-retry child:

- only selected sources with a changed target or latest `FAILED` attempt are fetched;
- prior `COMPLETED` source snapshots are linked as reused inputs and never modified;
- useful new source data triggers a new AI analysis from reused plus new snapshots;
- valid output atomically promotes new canonical values/assessment and completes the child `DONE`;
- a selected source that completes with no useful new data completes the child `DONE` with `NO_CHANGE`
  without AI rerun only when `baseline_assessment_id` references the still-valid active assessment;
  without a valid baseline the child is `FAILED`;
- all selected attempts failing, or useful data followed by terminal AI failure, completes the child `FAILED` without projection changes.

The company may remain `DONE` while a source-retry child is running because its previous valid assessment stays active. Job status, not destructive company projection changes, exposes retry progress.

An `AI_RETRY` child is available whenever the company has at least one COMPLETED source and no active
job. It creates no source attempt. At worker start it snapshots the latest canonical fields,
additional fields, contacts, and signals into the analysis input, using one traceable
`company-current:{company_id}:{updated_at}` evidence reference. It captures the prompt active at job
creation. The snapshot excludes prior AI assessment/projection fields from input evidence and records
saved manual field overrides as authoritative over conflicting older representations. Previous valid
assessment/canonical AI projections stay active unless valid replacement output is atomically
promoted.

### `source_attempts`

| Column | Type / constraint |
|---|---|
| `id`, `company_id`, `owning_job_id` | UUID references |
| `source_type` | `WEBSITE | LINKEDIN | CAREERS | NEWS` |
| `status` | `WAITING | CRAWLING | COMPLETED | FAILED | SKIPPED` |
| `attempt_number` | positive integer per job/source |
| `request_target` | sanitized URL/identifier |
| `raw_snapshot` | JSONB sanitized adapter result/evidence as originally collected; excludes secrets and full raw HTML; immutable once terminal |
| `normalized_snapshot` | JSONB normalized successful source data; immutable once COMPLETED |
| `snapshot_hash` | digest used to detect useful changes |
| `failure_code`, `failure_detail` | non-secret diagnostics |
| `started_at`, `finished_at` | timestamps |

```text
WAITING -> CRAWLING -> COMPLETED | FAILED
WAITING -> SKIPPED
```

Automatic transport retry remains inside an attempt's bounded policy and is recorded in attempt metadata; it does not rewrite another source attempt. A source attempt is successful only at `COMPLETED`.

### `job_source_inputs`

| Column | Type / constraint |
|---|---|
| `job_id`, `source_attempt_id` | composite PK/FKs |
| `usage` | `COLLECTED | RETRIED | REUSED` |
| `source_type` | copied/check constrained for deterministic query |

This table gives an AI attempt an immutable set of source snapshots. Reused parent snapshots remain owned by their original attempt.

### `analysis_attempts`

| Column | Type / constraint |
|---|---|
| `id`, `job_id` | UUID PK / FK |
| `trigger` | `INITIAL | AUTOMATIC_RETRY | MANUAL_AI_RETRY | SOURCE_RETRY` |
| `status` | `WAITING | RUNNING | COMPLETED | FAILED` |
| `attempt_number` | positive integer unique per job |
| `input_snapshot_hash`, `prompt_version` | required audit inputs |
| `raw_output_digest` | nullable digest; raw provider text is not logged |
| `validation_errors`, `failure_code`, `failure_detail` | nullable safe diagnostics |
| `assessment_id` | nullable FK; present only after valid output |
| `created_by_user_id`, `started_at`, `finished_at` | audit/timing |

```text
WAITING -> RUNNING -> COMPLETED | FAILED
```

A manual AI-only retry adds an attempt to the relevant job and reuses its successful `job_source_inputs`; it creates no source attempt and sends no source request. If the relevant job is `FAILED` only because AI failed, a valid manual attempt promotes its assessment and changes that job to `DONE`; a failed manual attempt leaves it `FAILED`. Any prior valid assessment remains active during and after failed retry attempts.

## Provenance, Contacts, and Signals

### `field_provenance`

| Column | Type / constraint |
|---|---|
| `id`, `company_id` | UUID PK / FK |
| `field_name` | canonical field identifier |
| `origin` | `MANUAL | IMPORTED | WEBSITE | LINKEDIN | CAREERS | NEWS | AI | LLM_RECOVERY` |
| `source_attempt_id`, `analysis_attempt_id`, `import_row_id` | exactly the applicable nullable origin reference |
| `source_url`, `observed_at`, `confidence` | nullable evidence metadata |

Existing source-precedence rules determine whether a successful retried source may change a canonical field. Original sanitized raw snapshots, normalized snapshots, and provenance are preserved. Full raw HTML and credentials are deliberately excluded from `raw_snapshot` under the security requirement.

### `contacts`

Contains company FK, name, title, LinkedIn URL, predicted email and prediction marker when available,
decision role when available, source attempt FK, timestamps, nullable AI `approach_hint`, and nullable
`approach_analysis_attempt_id`. Approach guidance is promoted only after contract-valid AI output and
must reference the existing contact ID; prior guidance remains untouched when a later AI attempt fails.

### `signals`

Contains company FK, signal type, event date, content, verification state, source URL, source attempt FK, and timestamps. LinkedIn posts and Careers/News results write signals.

## Opportunity Assessments and Output Mapping

### `opportunity_assessments`

Assessments are immutable. `companies.active_assessment_id` is promoted atomically only after contract-valid output and associated canonical field projection succeed.

| Column | Type / constraint |
|---|---|
| `id`, `company_id`, `job_id`, `analysis_attempt_id` | UUID references; one assessment per completed analysis attempt |
| `assessment_version` | increasing per company |
| `fit_score` | integer 0..100 |
| `opportunity_types` | approved unique enum array; required and may be empty |
| `budget_signal` | `HIGH | MEDIUM | LOW | UNKNOWN`; UNKNOWN means insufficient evidence for AI |
| `field_evidence` | required JSON list of field path, verification status, confidence, reason, and validated source-attempt evidence references |
| `company_stage`, `tech_stack`, `bant_timeline`, `budget_evidence`, `fit_note` | structured assessment fields |
| `call_brief` | structured AI call brief |
| `bg_summary`, `bg_overview`, `bg_business_model`, `bg_market_growth`, `bg_tech_team`, `bg_tech_landscape`, `bg_pain_points`, `bg_roadmap` | mapped prompt-driven background values; AI `bg_summary` is a synthesized maximum-500-character summary |
| `created_at` | timestamp |

### AI output-to-storage/API mapping

Every value in this mapping is copied from validated provider output produced from the captured
prompt and source evidence. Mapping and schema validation do not calculate scores or substitute
application-defined assessment/context values. Unsupported optional fields remain null.

| Structured output | Assessment storage | Promoted company/API field | Provenance |
|---|---|---|---|
| `opportunityTypes` | `opportunity_assessments.opportunity_types` | `companies.potential_fit` / `canonicalFields.potentialFit` | `AI`, `analysis_attempt_id` |
| `background.summary` | `opportunity_assessments.bg_summary` | `companies.bg_summary` / `canonicalFields.bgSummary` | AI attempt |
| `background.overview` | `...bg_overview` | `companies.bg_overview` / `canonicalFields.bgOverview` | AI attempt |
| `background.businessModel` | `...bg_business_model` | `companies.bg_business_model` / `canonicalFields.bgBusinessModel` | AI attempt |
| `background.marketGrowth` | `...bg_market_growth` | `companies.bg_market_growth` / `canonicalFields.bgMarketGrowth` | AI attempt |
| `background.techTeam` | `...bg_tech_team` | `companies.bg_tech_team` / `canonicalFields.bgTechTeam` | AI attempt |
| `background.techLandscape` | `...bg_tech_landscape` | `companies.bg_tech_landscape` / `canonicalFields.bgTechLandscape` | AI attempt |
| `background.painPoints` | `...bg_pain_points` | `companies.bg_pain_points` / `canonicalFields.bgPainPoints` | AI attempt |
| `background.roadmap` | `...bg_roadmap` | `companies.bg_roadmap` / `canonicalFields.bgRoadmap` | AI attempt |
| `callBrief` | `opportunity_assessments.call_brief` | `companies.bg_call_brief` / `canonicalFields.bgCallBrief` | AI attempt |
| `budgetSignal` | `opportunity_assessments.budget_signal` | `companies.budget_signal` / `canonicalFields.budgetSignal`; set origin `AI` | AI attempt |
| `fitScore` | `opportunity_assessments.fit_score` | `companies.fit_score` / `canonicalFields.fitScore` | AI attempt |
| `companyStage` | `opportunity_assessments.company_stage` | `companies.company_stage` / `canonicalFields.companyStage` | AI attempt |
| `techStack` | `opportunity_assessments.tech_stack` | `companies.tech_stack` / `canonicalFields.techStack` | AI attempt |
| `bantTimeline` | `opportunity_assessments.bant_timeline` | `companies.bant_timeline` / `canonicalFields.bantTimeline` | AI attempt |
| `budgetEvidence` | `opportunity_assessments.budget_evidence` | `companies.budget_evidence` / `canonicalFields.budgetEvidence` | AI attempt |
| `fitNote` | `opportunity_assessments.fit_note` | `companies.fit_note` / `canonicalFields.fitNote` | AI attempt |
| `fieldEvidence[]` | `opportunity_assessments.field_evidence` | `opportunityAssessment.fieldEvidence`; references `sources[].id` through `source-attempt:{id}` | AI attempt and immutable source attempt |
| `contactApproaches[].approach` keyed by exact `contactId` | `contacts.approach_hint` | `Contact.approachHint` | `contacts.approach_analysis_attempt_id`; item evidence refs are validated against supplied source inputs |
| Valid assessment identity | `assessment_version`, `analysis_attempt_id` | `activeAssessmentId`, `assessmentVersion`, `analysisAttemptId` | immutable audit link |

No mapping is inferred by an implementation task; this table and the versioned JSON Schema are authoritative technical mappings.

## Shared LinkedIn Throttle Coordination

### `provider_throttle_state`

| Column | Type / constraint |
|---|---|
| `provider` | PK; `LINKEDIN` row |
| `active_leases` | non-negative integer |
| `last_request_started_at` | nullable timestamp |
| `updated_at` | timestamp |

### `provider_throttle_leases`

| Column | Type / constraint |
|---|---|
| `id`, `source_attempt_id` | UUID PK / FK |
| `provider` | `LINKEDIN` |
| `acquired_at`, `expires_at`, `released_at` | timestamps |

Transactions and PostgreSQL row/advisory locking enforce configured maximum concurrent leases and minimum interval across all workers. Expiring leases recover crashed workers. HTTP 429 honors a valid `Retry-After` within the bounded retry policy. Exhaustion marks only the LinkedIn attempt `FAILED`; this mechanism reduces load but does not guarantee LinkedIn will never block access.

## Indexes and Integrity

- Unique email and session-token-hash indexes.
- Company normalized identity indexes described above.
- Runnable-job index on `(status, created_at)` and parent-job index.
- Source-attempt index on `(owning_job_id, source_type, attempt_number)`.
- AI-attempt unique index on `(job_id, attempt_number)` and assessment unique index on `analysis_attempt_id`.
- One active prompt partial unique index.
- Import-row unique index on `(import_id, row_number)`.
- Foreign keys prevent deleting source/analysis history referenced by provenance or assessments.
