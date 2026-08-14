# Specification-to-Implementation Traceability

## Method

`Complete` means the approved behavior has explicit design/contract representation, an implementation task, and at least one automated test task/target. It does not claim application code is already implemented. No criterion is Partial, Unresolved, Incomplete, dependency-order incorrect, blocked by a later story, or dependent on frontend rendering.

Code reality note: some task IDs in `tasks.md` have already been implemented in the repository even if they were still marked pending before this cleanup. In particular, prompt foundation (`T016`/`T017`) and the frontend client exist in code, while `T033` and `T040` remain pending as of this pass.

## Acceptance-Criteria Coverage

| AC | Design / contract | Implementation task(s) | Automated test task / target | Status |
|---|---|---|---|---|
| AC-001 | OpenAPI auth; users/sessions | T021–T022 | T019 `test_register_any_valid_unique_email` | Complete |
| AC-002 | 422 Problem; auth validation | T009, T021–T022 | T019 `test_invalid_registration_is_rejected` | Complete |
| AC-003 | session model/OpenAPI login/logout | T021–T023 | T019 `test_login_session_and_logout` | Complete |
| AC-004 | 401 Problem/auth dependency | T009, T021–T023 | T019 `test_invalid_credentials_and_protected_routes` | Complete |
| AC-005 | CompanySummary/list contract | T024 | T019 `test_company_list_fields_and_states` | Complete |
| AC-006 | CompanyCreate/422 mapping | T009, T030, T057 | T057 `test_blank_company_name_422` | Complete |
| AC-007 | create/duplicate/job contract and URL-shape rules | T030, T039 | T025 `test_manual_create_auto_queues`; `test_company_identity_normalization`; frontend `CreateCompanyPage URL validation` | Complete |
| AC-008 | job state model/completion | T035, T040 | T025 `test_async_initial_job_completion_policy` | Complete |
| AC-009 | source-attempt state model | T035, T040 | T025 `test_source_attempt_transitions_and_terms` | Complete |
| AC-010 | immutable snapshots/provenance | T034–T035 | T025/T028 `test_partial_source_failure_preserves_success` | Complete |
| AC-011 | child retry job/state/API | T037, T039–T040 | T026 `test_done_parent_failed_source_child_retry` | Complete |
| AC-012 | Website adapter contract | T031, T034–T035 | T025 `test_website_supported_data` | Complete |
| AC-013 | LinkedIn adapter/throttle | T018, T032, T035 | T029 `test_linkedin_normalizes_and_throttles` | Complete |
| AC-014 | careers/news adapters | T033–T035 | T025 `test_best_effort_signals` | Complete |
| AC-015 | Prompt-driven grounded AI schema/mapping, bounded provider payload, concrete multi-source reasons, Vietnamese narrative, and concise synthesis | T036 | T027 `test_gemini_adapter_requests_structured_json`, `test_source_snapshots_bound_analysis_payload_without_mutating_audit_data`, `test_prompt_driven_provider_values_round_trip_without_substitution`, `test_unknown_ai_budget_is_valid_when_evidence_is_absent`, `test_runtime_loader_includes_reference_routing_and_skill_content` | Complete |
| AC-016 | schema/evidence-reference gate and automatic attempts | T036 | T027 `test_ai_output_may_only_cite_references_supplied_to_that_attempt`, `test_invalid_ai_output_retries_never_promotes` | Complete |
| AC-017 | CompanyDetail partial shape and field-evidence disclosure | T040, T050 | T048 `test_partial_company_detail_shape`, frontend `shows traceable AI evidence on click without changing the prototype section order` | Complete |
| AC-018 | CSV parser + 400/422 | T043–T044, T057 | T041/T057 `test_bad_csv_or_headers_rejected` | Complete |
| AC-019 | persisted mixed preview, shared URL validation, Vietnamese row reasons | T043–T044 | T041 `test_mixed_preview_classification`; `test_invalid_urls_are_reported_per_row_in_vietnamese`; `test_regional_linkedin_company_url_is_invalid_for_csv` | Complete |
| AC-020 | transactional selected-row confirm | T045–T046 | T041 `test_confirm_imports_only_selected_valid_rows`, `test_confirm_rejects_invalid_or_duplicate_row_selection`; frontend `selects valid rows by default and imports only rows kept selected` | Complete |
| AC-021 | ordered duplicate detection | T012, T044–T045 | T041 `test_import_duplicate_priority_and_skip` | Complete |
| AC-022 | PENDING import trigger | T045, T047 | T041/T047 `test_imported_companies_remain_pending` | Complete |
| AC-023 | additional-field contract/JSONB/API | T043, T045, T050 | T042/T049 `test_known_additional_round_trip` | Complete |
| AC-024 | generic unknown/empty JSONB/API | T043, T045, T050 | T042/T049 `test_unknown_and_empty_additional_round_trip` | Complete |
| AC-025 | contact schema/projection and AI `contactApproaches` promotion | T048, T051–T052 | AI retry persistence test + ContactPage regression test | Complete |
| AC-026 | assessment schema/mapping/detail | T036, T050 | T027/T048 `test_assessment_detail_and_empty_opportunities` | Complete |
| AC-027 | Foundation snapshot/history | T016–T017, T054–T056 | T053/T056 `test_running_job_keeps_prompt_snapshot` | Complete |
| AC-028 | immutable default/reset-copy | T016, T054–T055 | T053 `test_reset_creates_new_default_copy_version` | Complete |
| AC-029 | OpenAPI error/background boundary | T009, T057 | T057 `test_http_and_async_error_mapping` | Complete |
| AC-030 | adapter protocols/fakes | T011, T031–T033, T036 | T025/T027/T029 adapter contract suites | Complete |
| AC-031 | secrets/log controls | T006, T010, T059, T063 | T059 `test_no_secret_in_repo_or_logs` | Complete |
| AC-032 | Compose/readiness | T002, T007, T014, T060 | T060 Compose smoke/readiness test | Complete |
| AC-033 | AC mapping gate | T058, T062 | T058 matrix validation/full suite | Complete |
| AC-034 | shared workspace | T024 | T019/T020 `test_accounts_share_companies_and_prompt` | Complete |
| AC-035 | preview cancel/no confirm | T045–T046 | T041 `test_cancel_or_no_confirm_creates_nothing` | Complete |
| AC-036 | precedence/provenance | T034, T037 | T028 `test_fixed_precedence_and_retry_provenance` | Complete |
| AC-037 | source status detail/terms | T040, T050 | T025/T048 `test_mixed_source_detail_uses_completed` | Complete |
| AC-038 | manual AI-only attempt/no refetch | T038–T040 | T026 `test_manual_ai_retry_reuses_sources_only` | Complete |
| AC-039 | previous assessment retention | T036, T038, T050 | T026/T048 `test_failed_ai_retry_retains_active_assessment` | Complete |
| AC-040 | useful source retry/promotion | T034, T037, T040 | T026/T028 `test_useful_child_retry_promotes_atomically` | Complete |
| AC-041 | retry fail/no-change retention | T037, T040, T050 | T026/T048 `test_retry_failure_or_no_change_retains_projection` | Complete |
| AC-042 | global LinkedIn throttle/429/isolation | T018, T032, T035 | T029 `test_shared_throttle_429_exhaustion_isolation` | Complete |
| AC-043 | imported vs AI budget origin and valid AI UNKNOWN | T036, T043, T050 | T027/T041/T042 `test_unknown_ai_budget_is_valid_when_evidence_is_absent`, `test_budget_origin_and_unknown_boundary` | Complete |
| AC-044 | bulk-delete OpenAPI/company lifecycle | T064–T066 | T066 `test_bulk_delete_companies_and_their_enrichment_history`, `test_bulk_delete_is_atomic_and_rejects_active_enrichment`, CompanyListPage confirmation/cancellation tests | Complete |
| AC-045 | Website-corpus financial extraction/provenance | T070 | T071 `test_financial_extraction` unit/integration suite | Complete |
| AC-046 | best-effort evidence-backed LLM Recovery/provenance | T072 | T073 `test_recovery` and Gemini recovery-schema tests | Complete |
| AC-047 | Company Detail signal cards/empty state | T067 | T068 CompanyDetail signal rendering and empty-state tests | Complete |

For AC-023 and AC-024: **Covered by backend contract and round-trip tests; frontend rendering is explicitly outside the MVP scope.** There is no generic UI dependency or unresolved UI status.

## Success-Criteria Coverage

| Criterion | Evidence tasks | Status |
|---|---|---|
| SC-001 backend journeys | T019, T025–T026, T041, T048, T053, T062 | Complete |
| SC-002 every AC automated/passing | T058, T062 | Complete |
| SC-003 partial-source preservation | T025, T028, T035, T062 | Complete |
| SC-004 invalid AI never promoted | T027, T036, T062 | Complete |
| SC-005 rejected CSV rows reported/create nothing | T041, T044–T046 | Complete |
| SC-006 invalid API input documented/blocked | T009, T057 | Complete |
| SC-007 canonical plus additional round trip | T042, T049–T050 | Complete |
| SC-008 Compose end-to-end | T060, T062 | Complete |
| SC-009 zero committed/logged secrets | T003, T010, T059, T063 | Complete |
| SC-010 five-day/two-developer delivery | all T001–T063; 80h capacity table and Day-4 freeze | Complete |

## Mandatory State-Model Traceability

| Rule | Spec | Design/contract | Tasks/tests | Status |
|---|---|---|---|---|
| DONE with optional FAILED source when ≥1 source COMPLETED + valid AI | FR-011, FR-031, AC-008/009 | data model job transitions; OpenAPI status enums | T025, T035, T040 | Complete |
| Source retry creates child; parent/success snapshots immutable | FR-017, AC-011 | `parent_job_id`, `job_source_inputs`, source-retry API | T026, T037, T039 | Complete |
| Only selected changed-target or latest-FAILED sources fetched | FR-017, AC-011 | SourceRetryRequest/selected array | T026, T037 | Complete |
| Useful new source reruns AI; baseline-required no-change/failure retains projection | FR-017/031, AC-040/041 | child state model/NO_CHANGE | T026, T037, T040 | Complete |
| AI-only retry creates attempt and no source calls | FR-017/020, AC-038 | AnalysisAttempt/AI retry API | T026, T038–T040 | Complete |
| Valid manual AI retry resolves FAILED → DONE without source reopening | FR-017/031, AC-038 | job/AI-attempt transition model | T013, T026, T038–T040 | Complete |
| Previous assessment active until valid atomic promotion | FR-017/020/033, AC-039–041 | immutable assessment/active pointer | T026, T034, T036–T038, T050 | Complete |

## HTTP and Processing Error Traceability (AC-029)

| Condition | Contract result | Test |
|---|---|---|
| unreadable/unsupported file or container syntax | 400 Problem | T057 |
| invalid JSON body structure, fields, or parameters | 422 ValidationProblem | T057 |
| unauthenticated | 401 Problem | T019/T057 |
| insufficient permission if an operation has one | 403 reusable Problem; no current role-specific operation | T057 reusable-contract validation |
| missing resource | 404 Problem | T057 |
| invalid resource state/duplicate | 409 Problem | T026/T041/T057 |
| unexpected synchronous API failure | 500 Problem | T057 |
| required dependency unavailable at request time | 503 Problem, optional Retry-After | T057/T060 |
| background source/AI failure after acceptance | job/source/AI-attempt FAILED status; no later HTTP error | T025/T026/T057 |

## Architecture-to-Requirement Coverage

| Component | Requirements | Tasks |
|---|---|---|
| Auth/shared workspace | FR-001–FR-004, FR-032 | T019–T024 |
| Normalization/manual creation | FR-005/006/009/031 | T012, T030, T039 |
| CSV and generic extras | FR-007–FR-010, FR-025 | T041–T047, T049–T050 |
| Immutable async state/retries | FR-011/016/017/031 | T013, T025–T026, T035, T037–T040 |
| Adapters/source precedence | FR-012–FR-016, FR-033 | T011, T018, T028–T035 |
| Financial extraction and best-effort recovery | FR-012–FR-016.1, FR-021, FR-033 | T070–T073 |
| AI/prompt/mapping | FR-018–FR-020, FR-024 | T016–T017, T027, T036, T053–T056 |
| Detail/contact | FR-021–FR-023 | T048–T052 |
| Signal-card presentation | FR-022 | T067–T068 |
| Confirmed company deletion | FR-034 | T064–T066 |
| Errors/security/Compose/testing | FR-026–FR-030 | T057–T063 |

## Dependency Audit

- Prompt seed/repository/resolution/snapshot are Foundation T016–T017; US1/US2 never wait for US5.
- Additional-field storage exists at T008 before import/detail tasks.
- Retry data model/protocols exist before T026/T037/T038.
- LinkedIn throttle exists before the real adapter and orchestration.
- No task depends on Company Detail frontend or Additional Information UI.
- Every test task either precedes its implementation or is an explicit release validation; no user story is blocked by functionality scheduled in a later story.

## Release Gate

T062 cannot pass unless all AC rows remain Complete in design coverage and their automated tests pass. Any implementation failure is reported as a failed test/task, not by weakening this matrix.
