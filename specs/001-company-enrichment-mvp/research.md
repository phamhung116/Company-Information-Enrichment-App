# Research: Company Enrichment Backend MVP

**Feature**: `001-company-enrichment-mvp`  
**Updated**: 2026-08-10

This document records technical decisions only. Approved behavior remains in `spec.md`.

## R1: One Python Codebase, Two Processes

**Decision**: FastAPI API and a worker run from the same Python 3.12 image/codebase.  
**Why**: maximizes reuse and minimizes five-day setup.  
**Rejected**: microservices (deployment/contract overhead); synchronous enrichment (violates async requirement).

## R2: PostgreSQL for Data, Durable Queue, and Coordination

**Decision**: PostgreSQL 16 with `FOR UPDATE SKIP LOCKED` job claims, row/advisory locks, JSONB, and transactional projections.  
**Why**: one required stateful service covers durability, queueing, import confirmation, prompt activation, retry immutability, and shared throttling.  
**Rejected**: Redis/Celery solely for queue/throttle (extra service/operations); in-memory queue (not durable/shared).

## R3: SQLAlchemy Async and Alembic

**Decision**: SQLAlchemy 2 async plus Alembic.  
**Why**: explicit transactions and constraints with conventional migration ownership.  
**Rejected**: raw SQL everywhere (slower consistent implementation); separate document store (unnecessary).

## R4: Canonical Typed Fields plus Backend-Only JSONB Extras

**Decision**: RFP Section 3 canonical fields are typed columns. Known noncanonical and unknown future CSV values use `additional_fields JSONB`.  
**Why**: typed business contracts plus lossless schema-independent import. The API returns `{}` when empty and generic key-value data otherwise.  
**Details**: `apolloLists;` normalizes to `apolloLists`; Apollo fields are passive; no frontend Additional Information section. `shortDescription` remains generic storage but is the FR-013/FR-033 exception that Website may populate with LinkedIn fallback and provenance.  
**Rejected**: column per CSV header/future header (migration-heavy); dropping unknown data (violates round trip); frontend rendering task (out of scope).

## R5: Imported versus AI Budget Origin

**Decision**: company storage and AI schema allow `HIGH | MEDIUM | LOW | UNKNOWN` with `IMPORTED | AI`
origin. AI UNKNOWN means insufficient evidence and is not a validation failure.
**Why**: preserves reference CSV faithfully while enforcing the RFP's generated-output vocabulary.  
**Rejected**: coercing UNKNOWN to null/LOW or treating evidence absence as a negative budget signal.

## R6: Opaque Database Sessions

**Decision**: opaque random cookie token, server-side hashed session, Argon2id password hash.  
**Why**: simple revocation for internal shared workspace.  
**Rejected**: OAuth (out of scope); stateless JWT (adds rotation/revocation work without benefit).

## R7: Persisted CSV Preview and Transactional Confirmation

**Decision**: preview rows retain raw, canonical, and additional values; confirmation locks and rechecks duplicates.  
**Why**: deterministic user confirmation and race-safe create-only-valid behavior.  
**Rejected**: client-only preview token; importing during preview.

## R8: Deterministic Duplicate Normalization

**Decision**: dedicated normalized website-domain, LinkedIn-company-URL, and name columns; service lookup priority exactly website→LinkedIn→name, protected by indexes.  
**Why**: consistent API/import decisions and concurrency protection.  
**Rejected**: fuzzy matching or merging (not approved).

## R9: HTTP-First Website Adapter with Browser Fallback

**Decision**: `httpx` extraction first, Playwright only for necessary rendered pages, with redirect/DNS SSRF checks.  
**Why**: faster/lighter common path while supporting dynamic pages.  
**Rejected**: browser-only crawling (costly) and generic crawler platform (too large).

## R10: Authorized LinkedIn Adapter with PostgreSQL Shared Throttle

**Decision**: isolated Playwright-capable adapter with runtime credentials. PostgreSQL leases/state enforce configurable global concurrency (default 1), request-start interval (default 5 seconds), and automatic retry count (default 3). Valid 429 `Retry-After` is honored.  
**Why**: meets cross-worker constraint without Redis. Lease expiry handles crashed workers.  
**Rejected**: per-worker semaphore (not shared); Redis solely for throttle; proxy farms; claim that throttling prevents blocking.  
**Risk**: valid LinkedIn access must be available and checked Day 1; provider blocking remains possible.

## R11: Immutable Job, Source, and AI Attempt History

**Decision**: terminal jobs never reopen for source work. Selective source retry creates a child job;
it links unchanged successful snapshots and creates attempts only for selected sources whose target
changed or whose latest attempt failed. AI-only retry creates an analysis attempt on an existing job
and no source attempts; valid output is the sole permitted FAILED → DONE status resolution.
**Why**: auditability and guaranteed preservation of successful data.  
**No-change rule**: useful retry data triggers AI; no useful data completes the child as `DONE/NO_CHANGE` only when a valid baseline assessment remains active, otherwise it is `FAILED`; projection remains unchanged.  
**Rejected**: mutate/requeue original job or source rows; refetch every source; replace current assessment before validation.

## R12: Assessment Promotion Is Atomic

**Decision**: analysis attempts and assessments are immutable; company canonical projection/active assessment pointer changes in one transaction only after schema validation.  
**Why**: old valid assessment remains available throughout retries and failures.  
**Rejected**: update in place or partial AI field writes.

## R13: Structured Opportunity Adapter and Explicit Mapping

**Decision**: provider-neutral AI adapter sends the immutable captured business prompt and evidence,
requests JSON, and validates the versioned Draft 2020-12 schema. The prompt and evidence are the sole
sources of assessment semantics; schema validation cannot introduce hidden scoring rules or fixed
conclusions. `opportunityTypes` is required, unique, may be empty, and if non-empty uses exactly four
enums. Empty means no suitable opportunity and never causes retry. Synthesized background content
must distill evidence, with `background.summary` limited to 500 characters. Populated AI fields cite
only supplied source-attempt evidence references; UNKNOWN evidence has zero confidence and no refs.
**Why**: approved prompt-controlled business judgment with deterministic, safe persistence.
**Mapping**: `data-model.md` explicitly maps every output field, all `bg*`, provenance, analysis attempt, and assessment version.  
**Rejected**: `minItems: 1`, `NO_FIT`, free-form opportunity strings, inferred field mapping,
application-defined scoring weights, fixed conclusions, and copied long source passages.

## R14: Prompt Infrastructure Is Foundation

**Decision**: immutable bundled system default, initial seed/version, repository/history, active resolution, and job snapshot happen before US1/US2. US5 exposes get/edit/reset. Reset creates a new version copied from the immutable default.  
**Why**: every initial job needs a prompt snapshot; late US5 dependency was invalid.  
**Rejected**: mutable singleton prompt; US2 depending on later US5.

## R15: HTTP versus Background Failure Boundary

**Decision**: `application/problem+json` maps unreadable/unsupported file or container syntax to 400; JSON body, field, and parameter validation to 422; unauthenticated to 401; permission failure to 403 if applicable; absent resource to 404; invalid state to 409; unexpected synchronous failure to 500; and request-time required-dependency failure to 503. After a processing request is accepted, provider/source/AI failures are status resources, not later HTTP errors.  
**Why**: aligns asynchronous semantics and AC-029.  
**Rejected**: returning 500 for an expected source failure after job creation; blindly adding 503 where no dependency exists.

## R16: Source and Job Terminology

**Decision**: source success `COMPLETED`; overall success `DONE`. Provider `SUCCEEDED`/legacy source `DONE` maps at adapter boundary.  
**Why**: prevents ambiguous state tests and API clients.

## R17: Testing and Observability Boundaries

**Decision**: deterministic fakes for all default automated tests; controlled opt-in real adapter smoke tests only. Structured allowlist logs contain IDs/states/safe codes, never prompts/raw pages/cookies/keys/authorization.  
**Why**: stable AC suite and sensitive-data protection inside 80 hours.  
**Rejected**: live providers in default CI; verbose provider payload logging.

## Source Conflict Register

| Conflict | Resolution |
|---|---|
| RFP import flow vs prototype pending flow | clarified spec: imported companies remain PENDING |
| RFP Section 3 groups vs broader CSV | canonical typed groups plus generic lossless extras |
| RFP AI budget vs CSV UNKNOWN | imported and AI UNKNOWN allowed with distinct origin/provenance |
| prototype source done wording | source maps to COMPLETED; overall job DONE |
| old planning retry mutation | immutable child source-retry job/new AI attempts |
| previous frontend-generic-panel note | removed; backend-only round trip |

## Remaining Technical Decisions

No material technical decision remains unresolved for implementation. Exact provider selectors and provider-specific extraction mappings are adapter implementation details validated by controlled fixtures and do not alter business contracts.
