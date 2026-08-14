# Tasks: Company Enrichment Backend MVP

**Input**: approved `spec.md`, `plan.md`, `research.md`, `data-model.md`, `contracts/`, `quickstart.md`, `traceability.md`  
**Capacity**: two developers × five working days × 8h = **80h**  
**Rules**: deterministic fake adapters in default tests; controlled real-adapter tests only; frontend
work is limited to prototype-approved screens and explicitly approved evidence disclosure; feature
freeze Day 4 noon.

Every implementation task has an owner, estimate, and explicit dependencies. `[P]` means safe to execute in parallel after listed dependencies. `[USn]` maps to the corresponding user story.

## Phase 1: Setup and Day-1 Gates (4h)

- [ ] T001 [Owner: Developer A] [Est: 1h] [Deps: none] Scaffold `apps/api/app`, API/worker entry points, `apps/api/pyproject.toml`, and test directories without implementing feature behavior.
- [ ] T002 [P] [Owner: Developer B] [Est: 0.5h] [Deps: none] Add planned `apps/api/Dockerfile`, root `docker-compose.yml`, and `.dockerignore` for API/worker/PostgreSQL.
- [ ] T003 [P] [Owner: Developer A] [Est: 0.5h] [Deps: none] Add placeholder-only `.env.example` and ensure local secret/environment files are ignored.
- [ ] T004 [P] [Owner: Developer B] [Est: 0.5h] [Deps: none] Configure pytest, async test fixtures, lint/type commands, and OpenAPI/JSON Schema validation dependencies in `apps/api/pyproject.toml`.
- [ ] T005 [Owner: Shared] [Est: 1.5h] [Deps: T002, T003] Validate Day-1 LinkedIn access/configuration through a controlled non-logging smoke check; record external prerequisite status and safe failure evidence without credentials.

## Phase 2: Foundation (19.5h)

**Gate**: all user stories depend on Foundation. Prompt snapshot support and LinkedIn coordination are here, not in US5.

- [ ] T006 [Owner: Developer A] [Est: 1h] [Deps: T001, T003] Implement typed settings in `apps/api/app/infrastructure/settings.py`, including queue, AI, and `LINKEDIN_MAX_CONCURRENCY=1`, `LINKEDIN_MIN_INTERVAL_SECONDS=5`, `LINKEDIN_MAX_RETRIES=3` validation.
- [ ] T007 [P] [Owner: Developer B] [Est: 1.5h] [Deps: T001, T002] Implement async DB lifecycle, transaction/session helpers, and `/health/ready` dependency checks in `apps/api/app/infrastructure/db.py` and `apps/api/app/api/health.py`.
- [ ] T008 [Owner: Developer B] [Est: 3h] [Deps: T006, T007] Implement the complete initial SQLAlchemy model and Alembic migration from `data-model.md`: shared companies/imports/sessions, prompt versions, jobs, job-source inputs, immutable source/AI attempts, assessments, provenance, contacts/signals, throttle state/leases, indexes, enums, and constraints. This includes the `provenance_origin` enum value `LLM_RECOVERY` required by LLM Recovery provenance writes.
- [ ] T009 [P] [Owner: Developer A] [Est: 1h] [Deps: T001] Implement request validation and reusable RFC 7807 problem handlers for 400/401/403/404/409/422/500/503 in `apps/api/app/api/errors.py`.
- [ ] T010 [P] [Owner: Developer A] [Est: 1h] [Deps: T006] Implement correlation IDs, allowlisted structured logging, and redaction in `apps/api/app/infrastructure/logging.py`.
- [ ] T011 [P] [Owner: Developer B] [Est: 1.5h] [Deps: T001] Implement application-owned Website/LinkedIn/Careers/News/AI adapter protocols, internal results/errors, status mapping to source `COMPLETED`, and deterministic fakes in `apps/api/app/adapters/`.
- [ ] T012 [P] [Owner: Developer A] [Est: 1.5h] [Deps: T001] Implement website-domain, LinkedIn-company-URL, and name normalization plus duplicate lookup order in `apps/api/app/companies/identity.py`.
- [x] T013 [Owner: Developer B] [Est: 2h] [Deps: T007, T008] Implement PostgreSQL durable job claim/lease/finish primitives with `FOR UPDATE SKIP LOCKED`, no terminal source-work reopening, and the sole valid-manual-AI `FAILED → DONE` resolution in `apps/api/app/enrichment/queue.py`.
- [x] T014 [Owner: Shared] [Est: 1h] [Deps: T006, T007, T009, T010, T013] Wire minimal API/worker startup, dependency readiness, and graceful shutdown in `apps/api/app/main.py` and `apps/api/app/worker.py`.
- [ ] T015 [P] [Owner: Developer A] [Est: 1h] [Deps: T009, T011] Build reusable authenticated API, fake-adapter, clock, and DB cleanup fixtures in `apps/api/tests/conftest.py`.
- [x] T016 [Owner: Developer B] [Est: 2h] [Deps: T008] Add immutable bundled system-default prompt content, seed version 1, prompt repository/history, and active-version resolution in `apps/api/app/prompts/`; reset behavior is not yet exposed.
- [x] T017 [Owner: Developer B] [Est: 1h] [Deps: T013, T016] Implement mandatory prompt version/content snapshot creation inside every enrichment-job creation transaction in `apps/api/app/enrichment/jobs.py`.
- [ ] T018 [Owner: Developer B] [Est: 2h] [Deps: T006, T008] Implement PostgreSQL-backed shared LinkedIn throttle leases, global concurrency/minimum-interval enforcement, lease expiry, and Retry-After scheduling in `apps/api/app/infrastructure/linkedin_throttle.py`.

## Phase 3: US1 — Register, Sign In, and View Shared Prospect List (6.5h)

- [ ] T019 [US1] [Owner: Developer A] [Est: 1.5h] [Deps: T015] Add automated acceptance tests for AC-001–AC-005 and AC-034 in `apps/api/tests/acceptance/test_us1_auth_workspace.py`.
- [ ] T020 [P] [US1] [Owner: Developer A] [Est: 0.5h] [Deps: T008, T015] Add session expiry/revocation and shared-workspace repository integration tests in `apps/api/tests/integration/test_sessions_workspace.py`.
- [ ] T021 [US1] [Owner: Developer A] [Est: 2h] [Deps: T008, T009, T019] Implement Argon2id registration/login/logout and opaque hashed DB sessions in `apps/api/app/auth/service.py`.
- [ ] T022 [US1] [Owner: Developer A] [Est: 1h] [Deps: T021] Implement `/auth/register`, `/auth/login`, `/auth/logout`, and `/auth/me` in `apps/api/app/api/auth.py`.
- [ ] T023 [US1] [Owner: Developer A] [Est: 0.5h] [Deps: T021] Implement authenticated-session dependency protecting company/import/enrichment/contact/prompt APIs in `apps/api/app/api/dependencies.py`.
- [ ] T024 [US1] [Owner: Developer A] [Est: 1h] [Deps: T012, T023] Implement shared company-list query, filters, pagination, and response projection in `apps/api/app/companies/queries.py` and `apps/api/app/api/companies.py`.

## Phase 4: US2 — Add and Asynchronously Enrich a Company (26.5h)

- [ ] T025 [US2] [Owner: Developer B] [Est: 1.5h] [Deps: T011, T013, T015, T017] Add acceptance tests for initial job/source/AI transitions, partial success, `COMPLETED` vs `DONE`, and name-only failure covering AC-008–AC-010, AC-012, AC-014, AC-037, and FR-031 in `apps/api/tests/acceptance/test_us2_enrichment.py`.
- [ ] T026 [P] [US2] [Owner: Developer B] [Est: 2h] [Deps: T008, T011, T015, T017] Add immutable source-retry child-job and manual AI-only retry acceptance/integration tests, including baseline-required DONE/NO_CHANGE and no-baseline failure, covering AC-011 and AC-038–AC-041 in `apps/api/tests/acceptance/test_us2_retries.py`.
- [ ] T027 [P] [US2] [Owner: Developer B] [Est: 1h] [Deps: T004, T015] Add JSON Schema/mapping tests: immutable prompt snapshot plus mandatory grounding policy; bounded analysis-only evidence payload without mutating stored snapshots; validation feedback on structured-output retry; concrete multi-source reasons when evidence permits; no application substitution of provider assessment/context values; synthesized `background.summary` maximum 500 characters; empty opportunity array valid/no retry; four unique enums valid; duplicate/unsupported/NO_FIT invalid; AI UNKNOWN budget valid/no retry with AI provenance; evidence references limited to supplied snapshots; and mapping/version/provenance complete for AC-015, AC-016, AC-026, AC-043 in `apps/api/tests/contract/test_ai_contract.py`.
- [ ] T028 [P] [US2] [Owner: Developer A] [Est: 1h] [Deps: T008, T011, T015] Add source-precedence/provenance and projection-preservation tests for AC-010, AC-036, AC-039–AC-041 in `apps/api/tests/unit/test_merge_provenance.py`.
- [ ] T029 [P] [US2] [Owner: Developer B] [Est: 1.5h] [Deps: T011, T015, T018] Add fake multi-worker LinkedIn tests for shared max concurrency, minimum interval, 429 Retry-After, bounded exhaustion, and isolation of other completed results covering AC-013 and AC-042 in `apps/api/tests/integration/test_linkedin_throttle.py`.
- [ ] T030 [US2] [Owner: Developer A] [Est: 1h] [Deps: T012, T017, T023, T025] Implement manual company create, conflict reference, atomic initial-job/prompt snapshot, auto-queue, and early response in `apps/api/app/companies/service.py`.
- [x] T031 [P] [US2] [Owner: Developer A] [Est: 2h] [Deps: T006, T011, T028] Implement SSRF-safe HTTP-first Website adapter with homepage-first discovery, sitemap/internal-link expansion, structured-data extraction, contact/social capture, and bounded browser fallback in `apps/api/app/adapters/website.py`.
- [x] T032 [US2] [Owner: Developer B] [Est: 2.5h] [Deps: T005, T006, T011, T018, T029] Implement authorized LinkedIn adapter using the shared throttle, 429/Retry-After, bounded retry exhaustion, sanitized failure, multi-actor Apify coverage for company/profile/posts/employees, and no Apollo calls in `apps/api/app/adapters/linkedin.py`.
- [ ] T033 [P] [US2] [Owner: Developer A] [Est: 1.5h] [Deps: T006, T011, T031] Implement minimal best-effort Careers and News adapters in `apps/api/app/adapters/careers.py` and `apps/api/app/adapters/news.py`.
- [x] T034 [US2] [Owner: Developer A] [Est: 2h] [Deps: T008, T028] Implement immutable sanitized raw and normalized snapshot persistence, fixed precedence, canonical projection candidates, the Website-owned/LinkedIn-fallback generic `shortDescription` exception, contacts/signals, and field provenance in `apps/api/app/enrichment/merge.py`.
- [x] T035 [US2] [Owner: Developer B] [Est: 2.5h] [Deps: T013, T017, T025, T031, T032, T033, T034] Implement INITIAL job orchestration with independent immutable source attempts, partial-source durability, and exact DONE/FAILED completion policy in `apps/api/app/enrichment/orchestrator.py`.
- [x] T036 [US2] [Owner: Developer B] [Est: 2h] [Deps: T027, T035] Implement prompt-driven AI adapter orchestration with the captured prompt as the sole business instruction, mandatory grounding and source-reliability policy, sanitized raw plus normalized source evidence, validated source-attempt references, valid UNKNOWN budget behavior, evidence synthesis/concise-summary guidance, no fixed application scoring or conclusions, bounded automatic attempts, authoritative output-to-storage mapping, validation, immutable assessment creation, and atomic promotion in `apps/api/app/enrichment/analysis.py`.
- [x] T070 [P] [US2] [Owner: Developer A] [Est: 1.5h] [Deps: T034, T035, T036] Implement the post-crawl financial extraction pass over completed Website corpus text, canonical casting, provenance, and retry-without-refetch handling in `apps/api/app/enrichment/merge.py` and `apps/api/app/enrichment/orchestrator.py`.
- [x] T071 [P] [US2] [Owner: Developer A] [Est: 1h] [Deps: T015, T070] Add financial extraction unit/integration tests for five-field extraction, null fallback, canonical casting, provenance, and retry-safe no-refetch behavior covering AC-045 in `apps/api/tests/unit/test_financial_extraction.py` and related integration tests.
- [x] T072 [US2] [Owner: Developer B] [Est: 1.5h] [Deps: T008, T034, T035] Implement best-effort LLM Recovery using sanitized completed-source snapshots, schema-validated values, evidence-only correction, safe failure continuation, and `LLM_RECOVERY` provenance in `apps/api/app/enrichment/recovery.py`, `apps/api/app/adapters/gemini.py`, and orchestration wiring.
- [x] T073 [P] [US2] [Owner: Developer B] [Est: 1h] [Deps: T015, T072] Add automated coverage for combined Website/LinkedIn recovery evidence, canonical casting, formatted headcount preservation, provenance, provider-compatible Gemini schema, and failure isolation covering AC-046 in `apps/api/tests/unit/test_recovery.py` and related orchestration tests.
- [ ] T037 [US2] [Owner: Developer B] [Est: 2h] [Deps: T026, T034, T035, T036] Implement child SOURCE_RETRY jobs: selected changed-target or latest-FAILED sources only, unchanged snapshot reuse, useful-data detection, conditional AI, baseline-required DONE/NO_CHANGE, and prior projection retention in the enrichment worker.
- [ ] T038 [US2] [Owner: Developer B] [Est: 1.5h] [Deps: T026, T036] Implement MANUAL_AI_RETRY attempts using saved job-source inputs with zero source-adapter calls and promote-only-valid behavior in `apps/api/app/enrichment/retries.py`.
- [x] T039 [US2] [Owner: Developer A] [Est: 1.5h] [Deps: T030, T037, T038] Implement company enrichment start, source-retry, and AI-only retry endpoints with 202/401/404/409/422/500/503 behavior in `apps/api/app/api/enrichment.py`.
- [ ] T040 [US2] [Owner: Developer A] [Est: 1h] [Deps: T035, T036, T037, T038] Implement job/detail query projection exposing parent/child links, REUSED attempts, source addresses/identifiers and states, analysis history, active assessment, safe reasons, and per-field "Chưa enrich" terminology in `apps/api/app/enrichment/queries.py`.

## Phase 5: US3 — Preview and Confirm CSV Import (8.5h)

- [ ] T041 [US3] [Owner: Developer A] [Est: 1h] [Deps: T015, T024] Add acceptance tests for malformed/missing headers, mixed preview, default selection of VALID rows, rejection of INVALID/DUPLICATE selections, selected-only confirm, cancel, duplicates, PENDING trigger, and imported budget origin covering AC-018–AC-022, AC-035, AC-043 in `apps/api/tests/acceptance/test_us3_import.py`.
- [ ] T042 [P] [US3] [Owner: Developer A] [Est: 1.5h] [Deps: T008, T015] Add contract/round-trip tests for known extras, unknown future headers, `{}`, value preservation, and `apolloLists;`→`apolloLists` covering AC-023 and AC-024 in `apps/api/tests/contract/test_company_additional_fields.py`.
- [ ] T043 [US3] [Owner: Developer A] [Est: 1.5h] [Deps: T012, T041, T042] Implement bounded CSV parsing, required headers, canonical/additional mapping, unknown-header preservation, Apollo-header normalization, and imported budget/origin validation in `apps/api/app/imports/parser.py`.
- [ ] T044 [US3] [Owner: Developer A] [Est: 1h] [Deps: T043] Implement persisted VALID/INVALID/DUPLICATE preview with row numbers, reasons, raw/canonical/additional values in `apps/api/app/imports/preview.py`.
- [ ] T045 [US3] [Owner: Developer A] [Est: 2h] [Deps: T008, T012, T044] Implement transactional selected-VALID-only confirm/cancel, non-selectable invalid/duplicate enforcement, duplicate recheck, lossless extras, and PENDING companies in `apps/api/app/imports/service.py`.
- [ ] T046 [US3] [Owner: Developer A] [Est: 1h] [Deps: T023, T045] Implement import preview/report/selected-row confirm/cancel routes and contract errors in `apps/api/app/api/imports.py`.
- [ ] T047 [US3] [Owner: Developer A] [Est: 0.5h] [Deps: T039, T045] Verify imported companies enqueue only through explicit enrichment start and never during preview/confirm in `apps/api/tests/integration/test_import_enrichment_trigger.py`.

## Phase 6: US4 — Retrieve Company and Contact Intelligence (4.5h)

- [ ] T048 [US4] [Owner: Developer A] [Est: 1h] [Deps: T040, T042] Add Company Detail/contact acceptance tests for partial fields, source detail, empty opportunity types, nested contact, AI-generated approach guidance tied to the exact contact and analysis attempt, and active old assessment during retry covering AC-017, AC-025, AC-026, AC-037, AC-039–AC-041 in backend acceptance tests.
- [ ] T049 [P] [US4] [Owner: Developer A] [Est: 1h] [Deps: T042] Add OpenAPI Company Detail contract tests for canonical typed keys and known/unknown/empty/additional round trip covering AC-023/AC-024; assert no frontend dependency in `apps/api/tests/contract/test_company_detail_contract.py`.
- [x] T050 [US4] [Owner: Developer A] [Est: 1.5h] [Deps: T034, T040, T048, T049] Implement Company Detail projection with canonical fields, generic additionalFields, sources, people, signals, active assessment/version/attempt, persisted field evidence with source resolution, and provenance; expose evidence through the contract and the approved Company Detail AI fields.
- [ ] T051 [P] [US4] [Owner: Developer A] [Est: 0.5h] [Deps: T034, T048] Implement contact detail projection including predicted-email labeling, provenance, and validated AI approach guidance in the company query/projection layer.
- [ ] T052 [US4] [Owner: Developer A] [Est: 0.5h] [Deps: T023, T050, T051] Complete Company Detail and contact GET routes in `apps/api/app/api/companies.py`.
- [x] T067 [US4] [Owner: Developer B] [Est: 1.5h] [Deps: T050] Update the Company Detail frontend signal section to render compact signal cards with type and observation date on the first line, summary on the next line, source URL on the final line, and the approved empty state when no signals exist in `apps/web/src/pages/CompanyDetailPage.tsx`.
- [x] T068 [P] [US4] [Owner: Developer B] [Est: 1h] [Deps: T067] Add or update frontend tests for signal card rendering and responsive stacking in `apps/web/src/pages/CompanyDetailPage.test.tsx`.
- [ ] T069 [US4] [Owner: Developer B] [Est: 0.5h] [Deps: T067, T068] Verify the company detail page still loads and signal layout remains legible at common desktop and mobile widths.

## Phase 7: US5 — Configure Opportunity Prompt (3.5h)

- [ ] T053 [US5] [Owner: Developer B] [Est: 1h] [Deps: T016, T017] Add prompt acceptance tests for active view, edit/new active version, immutable history, running-job snapshot, and reset-copy behavior covering AC-027/AC-028 in `apps/api/tests/acceptance/test_us5_prompt.py`.
- [ ] T054 [US5] [Owner: Developer B] [Est: 1h] [Deps: T016, T053] Implement prompt edit/activate and reset-as-new-version copied from immutable system default in `apps/api/app/prompts/service.py`.
- [ ] T055 [US5] [Owner: Developer B] [Est: 1h] [Deps: T023, T054] Implement prompt get/update/reset schemas/routes with validation and standard errors in `apps/api/app/api/prompts.py`.
- [ ] T056 [US5] [Owner: Developer B] [Est: 0.5h] [Deps: T017, T055] Add integration test proving US1/US2 job prompt snapshots work independently of US5 route implementation and later versions affect future jobs only in `apps/api/tests/integration/test_prompt_snapshots.py`.

## Phase 8: Integration, Security, Acceptance, and Demo (7h)

- [ ] T057 [Owner: Shared] [Est: 1h] [Deps: T022, T024, T039, T046, T052, T055] Validate final `contracts/openapi.yaml`, implement/test common problem responses including `/health/ready`, 500/503 applicability, and background-status error boundary covering AC-006, AC-018, AC-029 in `apps/api/tests/contract/test_openapi_errors.py`.
- [ ] T058 [P] [Owner: Developer A] [Est: 0.5h] [Deps: T048, T053, T057, T066, T068, T071, T073] Verify every AC-001–AC-047 appears in `traceability.md` and maps to at least one implementation task and automated test target, covering AC-033.
- [ ] T059 [P] [Owner: Developer B] [Est: 0.5h] [Deps: T010, T032, T036] Add automated secret/log-redaction scans and captured API/worker/build/test log assertions covering AC-031 in `apps/api/tests/contract/test_sensitive_data.py`.
- [ ] T060 [Owner: Shared] [Est: 1.5h] [Deps: T014, T057, T059] Complete Compose boot/readiness/migration/seed/worker health integration and documented commands covering AC-032 in `docker-compose.yml`, `.env.example`, and `quickstart.md`.
- [ ] T061 [P] [Owner: Developer A] [Est: 0.5h] [Deps: T057, T060] Update backend README/runbook with fake-default and controlled real-adapter commands, status terminology, retries, and external prerequisites.
- [ ] T062 [Owner: Shared] [Est: 1.5h] [Deps: T058, T059, T060, T061] Run full acceptance/contract/integration suite, Docker Compose walkthrough, feature-freeze regression, bug triage, and demo preparation; block release on any unmapped/failing AC.
- [ ] T063 [Owner: Developer B] [Est: 1.5h] [Deps: T031, T032, T059] Complete final SSRF/redirect, cookie/session, dependency-unavailable, and controlled real-adapter security tests; record provider-access blocker if Day-1 prerequisite remains unavailable.
- [x] T064 [Owner: Developer A] [Est: 2h] [Deps: T008, T024] Implement authenticated atomic single/bulk company deletion, associated-history cleanup, missing-record handling, and active-enrichment conflict protection in `apps/api/app/companies/deletion.py` and `apps/api/app/api/companies.py`.
- [x] T065 [Owner: Developer B] [Est: 2h] [Deps: T064] Implement current-page/multi-company selection, delete action, explicit confirmation/cancellation dialog, error handling, and responsive presentation in `apps/web/src/pages/CompanyListPage.tsx`.
- [x] T066 [Owner: Shared] [Est: 1h] [Deps: T064, T065] Add backend atomic-deletion and active-job tests, frontend confirmation/cancellation tests, and update the OpenAPI contract and traceability for AC-044.

## Dependencies and Execution Order

- Setup → Foundation → story implementation → Integration/Release.
- US1 depends on shared DB/errors/fixtures but not US5.
- US2 depends on prompt Foundation `T016–T017`, not US5.
- US3 depends on identity/storage, and can proceed in parallel with later US2 tasks after Foundation.
- US4 depends on enrichment projections and CSV field contract, not frontend work.
- US5 depends on prompt Foundation and can run in parallel after it.
- Feature freeze: Day 4 noon. Remaining Day 4/Day 5 work is integration, security, acceptance, fixes, and demo.

### Critical path

`T001 → T008 → T016 → T017 → T030 → T035 → T036 → T037/T038 → T039 → T057 → T060 → T062`

`T005 → T032 → T063` is the external LinkedIn path; absence of authorized access blocks controlled real-adapter acceptance but not fake-adapter implementation.

## Capacity Summary

| Assignment | Direct hours | Shared execution allocation | Effective total |
|---|---:|---:|---:|
| Developer A | 37.5 | 2.5 | 40.0 |
| Developer B | 36.0 | 4.0 | 40.0 |
| Shared | 6.5 | allocated above | 6.5 |
| **Project** | **80.0 total task hours** | — | **80.0** |

There is no schedule slack. Mandatory FR/AC work is not deferred. Only non-MVP frontend/UI, large-scale performance envelope, broad live-provider matrix, generic crawler infrastructure, roles/admin, Apollo API, and other unapproved extensions may defer.

## Acceptance Coverage Gate

`traceability.md` is the authoritative AC-to-task/test matrix. No AC may remain Partial, Unresolved, Incomplete, dependency-order incorrect, blocked by later tasks, or generic-UI unresolved before T062 completes. AC-023/AC-024 are backend contract and round-trip coverage only; frontend rendering is explicitly outside the MVP.
