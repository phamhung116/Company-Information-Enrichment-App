# Implementation Plan: Company Enrichment Backend MVP

**Feature**: `001-company-enrichment-mvp`  
**Branch**: `001-company-enrichment-mvp`  
**Date**: 2026-08-10  
**Specification**: `spec.md`

## Summary

Build a greenfield monorepo MVP with a Python backend codebase, a React/Vite frontend, an HTTP API process, and a PostgreSQL-backed worker process. PostgreSQL stores business data, immutable enrichment/attempt history, prompt versions, imports, sessions, a durable work queue, and shared LinkedIn throttle coordination. External Website, LinkedIn, Careers, News, and AI behavior sits behind adapters. Docker Compose runs API, worker, PostgreSQL, and the web client.

The clarified specification controls business behavior. This plan makes only technical choices. The fixed capacity is two developers × five working days × eight hours = **80 person-hours**.

## Source Alignment and Conflicts

- The clarified `spec.md` overrides earlier planning assumptions and resolves Q1–Q6.
- RFP Section 3 fields are canonical typed fields. Other known/unknown CSV fields round-trip generically; frontend rendering is outside the MVP.
- Budget values are `HIGH | MEDIUM | LOW | UNKNOWN` for imported storage and AI output; AI UNKNOWN
  represents insufficient evidence rather than a retryable schema failure, and origin remains explicit.
- LLM Recovery provenance writes use the dedicated `provenance_origin` enum value `LLM_RECOVERY`;
  the initial schema/migration set must include that value so recovery persistence remains
  schema-compatible.
- The prototype source-success wording maps to `COMPLETED`; overall success is `DONE`.
- Manual creation auto-enriches; CSV confirmation leaves records `PENDING`.
- Apollo fields are import-only; there is no Apollo adapter or API integration.

## Technical Context

| Area | Decision | Justification |
|---|---|---|
| Language/API | Python 3.12, FastAPI, Pydantic v2 | small team, explicit validation/OpenAPI, shared models |
| Persistence | PostgreSQL 16, SQLAlchemy 2 async, Alembic | transactions, JSONB, row locking, durable queue and shared throttling without another service |
| Worker | Same image/codebase; DB claim loop using `FOR UPDATE SKIP LOCKED` | smallest durable async design; no Redis/Celery operational burden |
| HTTP/browser | `httpx` plus Playwright fallback | bounded HTTP-first extraction; website crawl follows internal about/careers/blog/news links, reads structured data where available, and falls back to browser when pages are JS-heavy |
| LinkedIn | Apify multi-actor pipeline | company profile actor plus posts and employee actors for broader coverage |
| CSV | Python `csv` streaming with file/row/column limits | sufficient for MVP, deterministic, low dependency overhead |
| AI | provider-neutral, prompt-driven adapter with JSON Schema Draft 2020-12 validation | captured prompt controls business judgment; schema controls structure without hidden scoring logic |
| Auth | opaque DB-backed cookie sessions, Argon2id password hashing | revocable simple session model for one shared workspace |
| Tests | pytest, pytest-asyncio, httpx ASGI client, deterministic fake adapters | every AC automated without relying on unstable live providers |
| Packaging | Docker Compose: `api`, `worker`, `db`, `web` | complete reproducible MVP |
| Frontend | React 18, Vite, TypeScript | existing UI client for list, detail, contact, create, import, prompt settings, and signal presentation |

## Constitution Check

| Principle | Design evidence | Result |
|---|---|---|
| Specification fidelity | no business rule beyond clarified spec; conflict register retained | PASS |
| Every AC has tests | traceability maps AC-001–AC-043 to implementation and automated test tasks | PASS |
| Explicit API contracts | OpenAPI validation plus 400/401/403/404/409/422/500/503 problem responses | PASS |
| Adapter-based async enrichment | application-owned adapters and durable worker queue | PASS |
| Partial success durable | immutable source snapshots/attempts and child retry jobs | PASS |
| Structured validated AI | JSON-only adapter request and schema gate before assessment promotion | PASS |
| Secrets protected | runtime injection, allowlist logging, redaction/secret-scan gates | PASS |
| Compose/time box | three-service Compose and 80-hour assignment | PASS |

Post-design re-check: no violation is introduced by the data model, contracts, retry model, or task schedule.

## Architecture

```text
API process --------------------------- PostgreSQL 16
 auth/companies/imports/prompts/jobs      business rows
 request validation/problem errors        immutable attempts/snapshots
 enqueue and status reads                 durable queue + prompt history
           |                               LinkedIn throttle leases/state
           v
Worker process
 job orchestrator -> source adapters -> immutable source snapshots
                  -> merge/provenance -> AI adapter/schema validator
                                      -> atomic assessment promotion
```

The frontend client is part of the repository and exercises the documented backend contract. Default tests use fake adapters; real provider checks are controlled opt-in integration tests.

## Module Structure

```text
apps/api/
├── app/
│   ├── api/                 # routes, dependencies, RFC 7807 handlers
│   ├── auth/                # users, sessions, hashing
│   ├── companies/           # canonical/additional projection, duplicate normalization
│   ├── imports/             # preview, confirmation, round-trip mapping
│   ├── enrichment/          # jobs, attempts, orchestration, merge, retries
│   ├── prompts/             # immutable default, versions, active resolution, snapshots
│   ├── adapters/            # protocols, fakes, website/linkedin/careers/news/AI
│   ├── infrastructure/      # DB, queue, LinkedIn throttle, logging/settings
│   ├── models/              # SQLAlchemy tables
│   └── schemas/             # Pydantic/API and AI mapping models
├── migrations/
├── tests/{unit,contract,integration,acceptance}/
├── Dockerfile
└── pyproject.toml
apps/web/
├── src/
├── package.json
└── vite.config.ts
docker-compose.yml
.env.example
```

These are planned implementation locations, not application code created during this planning step.

## Foundation Before User Stories

Foundation includes all prerequisites used by US1/US2:

1. settings, DB/session primitives, error/logging middleware, queue claim loop, adapter protocols/fakes;
2. complete initial schema, including immutable jobs/source attempts/AI attempts/assessments/provenance;
3. bundled immutable system-default prompt, seed/version 1, prompt repository/history, active resolution, and prompt snapshot creation at every job creation;
4. PostgreSQL shared LinkedIn throttle coordinator and environment settings.

US5 adds only prompt viewing/editing/reset APIs and tests. Reset creates a new active version copied from the immutable default and never mutates the default or history. US1/US2 do not depend on US5.

## Core Workflows

### Authentication and shared workspace

Opaque secure cookies reference hashed, revocable DB sessions. Company and prompt queries have no owner filter. A future permission check would return documented 403, but the MVP has no roles and therefore no current permission-specific endpoint.

### Manual create and CSV import

Manual create validates/normalizes name, website, and LinkedIn, detects duplicates in website→LinkedIn→name order, inserts a company, captures the active prompt, and queues an INITIAL job in one transaction. Duplicate response is 409 with existing company ID. The existing frontend mirrors these flows in the shared workspace client.

CSV preview stores raw/canonical/additional values and classifies every parseable row. Confirmation locks/revalidates the preview and creates only VALID rows; created companies stay `PENDING`. Known extras and unknown future headers round-trip through JSONB. `apolloLists;` normalizes to `apolloLists`; `{}` is valid. `shortDescription` remains generic but is the explicit Website-owned/LinkedIn-fallback enrichment exception with provenance.

### Initial enrichment and completion

1. Worker atomically claims `PENDING`, changes job to `ENRICHING`, and uses its prompt snapshot.
2. Each available source creates an immutable attempt: `WAITING → CRAWLING → COMPLETED | FAILED`; unavailable source addresses become `SKIPPED`.
3. Each sanitized raw adapter snapshot and normalized snapshot is saved independently. Merge applies
   source precedence and provenance without deleting original or losing evidence; credentials and
   full raw HTML are excluded. Website crawling starts from the home page, expands through sitemap
   URLs when present, follows same-domain about/careers/contact/blog/news links, reads structured
   data and page text for supported fields, and can fall back to a browser-rendered pass when HTML
   is sparse or client-rendered. After merge, the runtime runs a financial-only pass over the
   completed Website corpus text to populate the five canonical financial fields when supported, and
   may then run a best-effort LLM recovery pass to fill missing canonical fields or correct clearly
   malformed values using merged company state plus raw and normalized evidence.
4. At least one `COMPLETED` source enables AI. No completed source makes the job `FAILED`.
5. AI attempts use `WAITING → RUNNING → COMPLETED | FAILED`; the captured prompt and evidence control
   every assessment/context value. A mandatory grounding policy prevents factual fabrication and
   governs source reliability without adding scoring rules. Successful sanitized raw and normalized
   snapshots receive stable evidence references; invalid structure/enums/references retry automatically
   within the configured limit. The application does not calculate or substitute fixed conclusions.
6. `opportunityTypes: []` and AI `budgetSignal: UNKNOWN` are valid and do not retry. UNKNOWN means
   the collected evidence did not support a budget conclusion.
   LLM Recovery remains best-effort; its provenance writes require the `LLM_RECOVERY` enum value
   to exist in the database schema before the worker can persist them safely.
7. A valid AI attempt atomically creates/promotes the provider result as an immutable assessment and
   canonical projection. Background content is evidence synthesis rather than copied source text;
   `background.summary` is capped at 500 characters.
8. An INITIAL job becomes `DONE` when at least one source is `COMPLETED` and AI output is valid, even
   if optional sources are `FAILED`. The only no-new-AI DONE case is a source-retry child with
   `NO_CHANGE` and a still-valid baseline assessment. Source success is never called DONE.

### Manual AI-only retry

Allowed only after successful source collection and terminal AI failure. It creates a new `MANUAL_AI_RETRY` analysis attempt linked to the job, reuses its successful snapshot inputs, and invokes no source adapter. Failed attempts remain auditable. Only valid output promotes a new assessment; failure retains any previous valid active assessment. A job failed solely for AI may use the sole recovery transition `FAILED → DONE` after the valid manual attempt, without an ENRICHING/source-work transition.

### Current-data AI reanalysis

Company Detail may queue an `AI_RETRY` child after at least one source has COMPLETED and while no job
is active. This path invokes no source adapter. The worker snapshots the latest stored company,
additional-field, contact, and signal data so saved manual edits participate in analysis, and runs the
prompt captured when the child was created. The snapshot marks manual overrides as authoritative and
excludes prior AI assessment/projection fields so stale synthesized conclusions cannot override newly
saved facts. The previous assessment stays active until valid output is atomically promoted. This is
distinct from the terminal-failure manual retry above, which intentionally
reuses its original job inputs and prompt.

### Manual company-field updates

`PATCH /companies/{companyId}` accepts only the documented non-AI canonical fields. It performs
partial validation, repeats duplicate normalization for identity changes, sets `manuallyEdited`, and
appends MANUAL field provenance. AI assessment and synthesized-context fields remain prompt-owned.

The same operation accepts a partial `sourceTargets` object. Website and LinkedIn changes flow
through canonical identity validation; Careers and News overrides use the dedicated company
`source_targets` JSON object so runtime crawl configuration never pollutes CSV `additionalFields`.
Company Detail resolves all four effective targets. After initial source attempts exist, retry uses a
SOURCE_RETRY child; the INITIAL operation cannot be used to refetch every source. The client submits
only sources whose target changed or whose latest attempt is FAILED.

### Selective source retry from a terminal job

The API validates each selected source either has a changed current target or a latest FAILED attempt,
then creates a `SOURCE_RETRY` child with `parentJobId`, selected types, reason, baseline assessment,
and prompt snapshot. Parent job and its attempts stay terminal/immutable. The child references
unchanged COMPLETED snapshots as REUSED and fetches only selected sources.

- Useful new retry data: combine reused and new snapshots, rerun AI, and promote only on valid output.
- No useful new data: child ends `DONE/NO_CHANGE` with no AI call or projection mutation only when its
  valid baseline assessment remains active; without a valid baseline it ends `FAILED`.
- All selected sources fail, or valid AI cannot be produced after useful data: child `FAILED`; old projection stays active.
- Existing precedence/provenance controls whether retried evidence changes canonical data.

The company can remain `DONE` while the child is active because the previous assessment remains available.

## Shared LinkedIn Throttling

PostgreSQL throttle state/leases plus row or advisory locking coordinate every worker. Defaults are:

```env
LINKEDIN_MAX_CONCURRENCY=1
LINKEDIN_MIN_INTERVAL_SECONDS=5
LINKEDIN_MAX_RETRIES=3
```

The coordinator enforces global concurrency and request-start interval. Expiring leases recover crashed workers. A valid 429 `Retry-After` is respected; otherwise bounded backoff applies. The LinkedIn adapter stops waiting if the job deadline would expire before a lease can be acquired. Exhaustion fails only LinkedIn. LinkedIn collection may use multiple Apify actors to gather firmographic, employee, and post-level data. The design avoids Redis solely for this feature and does not claim blocking prevention.

## AI Output Mapping

`data-model.md` is the authoritative mapping table. It explicitly maps `opportunityTypes → opportunity_types → potentialFit`, `callBrief → call_brief → bgCallBrief`, `budgetSignal` with AI origin, every `background.* → bg_* → bg*`, `fieldEvidence → field_evidence → opportunityAssessment.fieldEvidence`, `contactApproaches[].approach → contacts.approach_hint → Contact.approachHint`, other potential-fit fields, provenance, analysis attempt, and assessment version. Implementation tasks must use that table and may not infer names.

## API and Error Strategy

OpenAPI defines auth, company list/create/detail/contact, enrichment start/status, source-retry, AI-only retry, import preview/report/confirm/cancel, prompt get/update/reset, and `/health/ready`.

- unreadable/unsupported file or container syntax that cannot form validation input: 400; JSON body,
  field, and parameter structure/value validation: 422;
- unauthenticated: 401; insufficient permission if applicable: 403; missing resource: 404;
- duplicate or operation invalid in current state: 409;
- unexpected synchronous API error: 500;
- required DB/queue/provider dependency unavailable at request time: 503;
- background source or AI failure after 202/201 acceptance: recorded in job/source/AI-attempt status, never retroactively converted into an HTTP error.

All applicable errors share `application/problem+json` with `type`, `title`, `status`, `code`, `detail`, and `requestId`. Sensitive provider detail is sanitized.

## Security and Logging

- Environment/mounted secrets only; placeholders in `.env.example`; `.gitignore` covers local secret files.
- Cookies use HttpOnly, Secure outside local development, SameSite, expiry, rotation/revocation.
- Passwords use Argon2id. No secret/raw prompt/raw HTML/authorization data in logs.
- URL normalization and SSRF checks cover initial and redirected targets.
- Structured logs use allowlisted IDs, state transitions, safe codes, timing, and redaction.
- Day-1 valid LinkedIn access/configuration is an external prerequisite; no credential is committed.

## Testing Strategy

- Unit: normalization, precedence, state transitions, retry eligibility, AI mapping/schema, prompt snapshots, throttle math, SSRF/redaction.
- Contract: OpenAPI error shapes/statuses, AI empty/invalid opportunity cases, imported-vs-AI budget, known/unknown/empty/additional/apolloLists round-trip, adapter status mapping.
- Integration: PostgreSQL queue claims, cross-worker LinkedIn concurrency/interval leases, immutable parent/child records, atomic assessment promotion, prompt seed/history.
- Acceptance: every AC-001–AC-043 maps to at least one automated test task and named test target in `traceability.md`.
- Provider tests: deterministic fakes by default; real adapter tests only controlled/opt-in with valid credentials.
- Release: Docker Compose boot/readiness, security/secret scan, full acceptance, demo walkthrough.

## Five-Day Delivery and Capacity

`tasks.md` assigns **80h exactly**: Developer A 37.5h direct, Developer B 36h direct, and 6.5h Shared. Shared pairing is scheduled as 2.5h A + 4h B, resulting in 40h effective load each.

| Day | Developer A | Developer B | Shared gate |
|---|---|---|---|
| 1 | scaffold, settings, API errors/logging, identity primitives | DB/schema, queue, adapters, prompt foundation, throttle; validate LinkedIn access | contracts compile, migrations/seed plan executable, LinkedIn prerequisite checked |
| 2 | auth/shared workspace and manual create | initial orchestration, source/AI attempt lifecycle | manual create queues prompt-snapshotted job |
| 3 | Website/careers/news, merge/provenance, API endpoints | LinkedIn/throttle, AI validation/mapping, retry workflows | fake-adapter enrichment/retry vertical slice |
| 4 | CSV round-trip/import and API contract tests | prompt APIs, integration/state tests | **feature freeze by noon**; remainder integration/security/acceptance/bug fixing |
| 5 | acceptance fixes, docs/demo | acceptance fixes, SSRF/security | Compose, readiness, secret scan, full acceptance, demo preparation |

Day 4 afternoon and Day 5 are primarily validation and stabilization; no discretionary feature work enters after freeze.

### Critical path

`T001 → T008 → T016 → T017 → T030 → T035 → T036 → T037/T038 → T039 → T057 → T060 → T062`.

LinkedIn access validation (`T005`) is an external Day-1 gate for real-adapter completion, while fake-adapter work can proceed.

### Safely deferrable, non-mandatory items

Only items not required by an FR/AC may defer: large-scale performance envelope/10k import optimization, broad live-provider compatibility matrix, generic crawler framework, admin roles, Apollo API, and advanced distributed infrastructure. Mandatory retry, throttle, prompt, contract, Compose, signal presentation, and acceptance tasks are not deferrable.

## Risks and Mitigations

| Risk | Mitigation / consequence |
|---|---|
| LinkedIn access unavailable or blocked | validate Day 1; adapter/fakes preserve development; real MVP demo is blocked until authorized configuration exists |
| Provider DOM/API changes | isolated adapter, controlled smoke test, fixture contract tests, safe FAILED outcome |
| Five-day schedule has no slack | exact 80h capacity, early foundation, Day-4 freeze, strict no-frontend/no-extra-infrastructure scope |
| Retry history increases model complexity | minimal four-record design: jobs, source attempts/inputs, AI attempts/assessments |
| AI output instability | strict schema, bounded retry, immutable prior assessment and atomic promotion |
| Shared throttle coordination failure | transactional PostgreSQL leases with expiration and multi-worker integration tests |

## Artifact Outputs

- `research.md`: technical decisions and rejected alternatives.
- `data-model.md`: storage, full state transitions, mapping, provenance, throttle records.
- `contracts/openapi.yaml`: HTTP and async status contract.
- `contracts/opportunity-analysis.schema.json`: structured AI validation.
- `contracts/company-field-contract.md`: canonical/additional/backend-only field representation.
- `contracts/source-adapters.md`: adapters, status mapping, retries, throttle.
- `quickstart.md`: Compose, configuration, error/status/retry walkthroughs.
- `traceability.md`: FR/AC-to-components/tests/tasks.
- `tasks.md`: dependency-ordered 80-hour execution plan.
