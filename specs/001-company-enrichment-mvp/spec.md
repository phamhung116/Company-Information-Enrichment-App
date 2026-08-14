# Feature Specification: Company Enrichment Backend MVP

**Feature Branch**: `master` (no branch-creation hook configured)

**Created**: 2026-08-10

**Status**: In Progress

**Input**: Backend MVP for the Company Enrichment and Opportunity App, derived from the RFP,
project constitution, prototype flows, and reference CSV in that priority order.

## Clarifications

### Session 2026-08-13 — LLM Recovery

- Q: If optional LLM Recovery fails, how should the job continue? → A: Record a safe diagnostic and
  continue to opportunity analysis because recovery is best effort.
- Q: May recovery correct an already mapped value? → A: Yes, when the supplied crawl evidence
  supports that the mapped value is malformed or lower quality; do not guess unsupported values.
- Q: Does recovery receive LinkedIn evidence? → A: Yes, sanitized raw and normalized snapshots from
  completed LinkedIn attempts are eligible evidence alongside other completed sources.
- Q: How is recovery provenance stored? → A: Use the dedicated `LLM_RECOVERY` provenance origin; the
  database enum must exist before a worker writes recovery provenance.

### Session 2026-08-10

- Q: Khi một file CSV có cả dòng hợp lệ, dòng lỗi và dòng trùng, hệ thống phải xử lý toàn bộ file như
  thế nào? → A: Hiển thị bản xem trước gồm tất cả dòng hợp lệ, lỗi và trùng lặp; báo lỗi hoặc lý do
  trùng trên từng dòng; chỉ sau khi người dùng xác nhận mới import các dòng hợp lệ.
- Q: Khi nhiều nguồn enrichment trả về giá trị khác nhau cho cùng một trường, hệ thống phải chọn giá
  trị chuẩn nào? → A: Website ưu tiên cho thông tin liên hệ, mô tả và công nghệ; LinkedIn ưu tiên cho
  ngành, nhân sự, người liên hệ và bài đăng; careers/news chỉ tạo signals; AI chỉ ghi trường AI; dùng
  nguồn khác khi nguồn ưu tiên không có giá trị và giữ provenance của mọi nguồn.
- Q: Khi người dùng retry một enrichment bị lỗi hoặc chỉ thành công một phần, những bước nào phải chạy
  lại? → A: Chỉ chạy lại các nguồn FAILED; chạy lại AI nếu retry bổ sung hoặc thay đổi dữ liệu nguồn.
- Q: Nếu prompt được thay đổi trong khi một enrichment đang chạy nhưng chưa đến bước AI, job đó phải
  dùng phiên bản prompt nào? → A: Dùng phiên bản prompt tại thời điểm enrichment bắt đầu.
- Q: Ai được phép tự đăng ký hoặc đăng nhập vào công cụ nội bộ này? → A: Chỉ địa chỉ email thuộc
  đúng miền nội bộ `@hilab.asia`; không yêu cầu mã mời hoặc phê duyệt trước.

### Session 2026-08-10 — Post-Analysis Decisions

- `opportunityTypes` is a required array that MAY be empty to mean no suitable opportunity. Non-empty
  values are unique and limited to `STAFF_AUG`, `AI_PLATFORM`, `PROJECT_BASED`, and
  `SOLUTION_PARTNER`. An empty array is valid and MUST NOT trigger AI retry.
- After terminal AI failure, an authenticated user MAY retry AI only using previously successful
  source snapshots. Source collection MUST NOT run again, and every AI attempt remains auditable.
- Retrying failed sources from a completed job creates a child retry job. The original job and all
  successful source snapshots remain immutable; a replacement assessment or canonical projection is
  promoted only after useful new source data and valid AI output exist.
- Prompt default storage, active-version resolution, history, and job-start snapshots are foundational
  capabilities. Prompt editing and reset remain the US5 user journey.
- Imported and AI-generated `budgetSignal` accept `HIGH`, `MEDIUM`, `LOW`, or `UNKNOWN`. For AI,
  `UNKNOWN` means that collected evidence does not support a budget conclusion and MUST NOT trigger
  retry. Field origin and provenance distinguish imported and AI-generated values.
- Additional CSV fields are backend-only in the MVP. They round-trip through the Company Detail API;
  frontend rendering is explicitly outside scope.
- Financial extraction is a post-crawl pass over the captured Website corpus. It may populate only
  the five canonical financial fields from validated output, records per-field provenance, and
  reuses the same Website snapshot text on retry without refetching.
- A successfully completed source uses `COMPLETED`; `DONE` is reserved for a successfully completed
  overall enrichment job.

### Session 2026-08-12 — Prompt-Driven AI Decisions

- The captured opportunity prompt and collected evidence are the sole sources of business judgment
  for every AI-assessment and synthesized-context value. The application MUST NOT impose hidden
  scoring weights, fixed opportunity conclusions, fixed budget conclusions, or substitute assessment
  text that is not directed by that prompt and evidence.
- The structured-output contract governs field presence, data types, allowed enum values,
  uniqueness, safe length limits, evidence-status semantics, and evidence references limited to the
  supplied source snapshots. These validation constraints do not define how the AI reaches its
  business assessment or impose scoring criteria.
- AI-generated background fields MUST synthesize and distill the available evidence rather than copy
  long source passages. `background.summary` MUST be concise and MUST NOT exceed 500 characters;
  optional fields unsupported by the prompt or evidence remain null rather than being invented.
- A version-controlled mandatory grounding policy governs evidence use, uncertainty, source
  reliability, secret handling, and factual non-fabrication. It takes precedence over conflicting
  editable prompt text but MUST NOT add scoring criteria, weights, or fixed business conclusions.

### Session 2026-08-12 — Crawler and Source Mapping

- Q: May Website and LinkedIn fill a field when its preferred source is empty? → A: Yes. Apply the
  approved precedence first, then use the other source only as a fallback and preserve provenance.
- Q: How are variant Apify LinkedIn actor shapes normalized? → A: Prefer an address marked
  `isHeadquarters` or `headquarter`; extract `name` or `title` from industry objects; compose a
  contact name from `firstName` and `lastName`; prefer `currentPosition` over `headline`; and map
  company phone and actor-provided email values when present.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Access the Internal Company Workspace (Priority: P1)

An internal sales user registers or signs in with email and password, views the company workspace,
and signs out when finished. The company list provides the summary data needed to decide which record
to inspect or enrich.

**Why this priority**: All company and enrichment workflows require authenticated access, and the
company list is the starting point shown by the reference flow.

**Independent Test**: Create an account, establish and end a session, and retrieve a company list
containing summary fields and enrichment states without using any enrichment source.

**Acceptance Scenarios**:

1. **AC-001 / FR-001** — **Given** an unregistered, syntactically valid `@hilab.asia` email and a
   password satisfying documented validation, **When** the user registers without an invitation or
   prior approval, **Then** an account is created and the response follows the documented success
   contract.
2. **AC-002 / FR-001, FR-003** — **Given** missing, malformed, non-`@hilab.asia`, or otherwise invalid
   authentication input, or an email already registered, **When** registration or login is attempted,
   **Then** no account/session is created and a documented validation or conflict error identifies
   the reason.
3. **AC-003 / FR-002** — **Given** a registered account, **When** correct credentials are submitted,
   **Then** an authenticated session is established; when logout is requested, that session can no
   longer access protected operations.
4. **AC-004 / FR-002, FR-003** — **Given** invalid credentials or no valid session, **When** a
   protected company operation is requested, **Then** access is denied using a documented error
   response and no company data is returned.
5. **AC-005 / FR-004** — **Given** stored companies in different enrichment states, **When** an
   authenticated user retrieves the company list, **Then** each result includes company name,
   website when available, industry when available, employee count when available, overall
   enrichment status, and fit score when available.
6. **AC-044 / FR-034** — **Given** an authenticated user has selected one or more companies whose
   enrichment jobs are not pending or running, **When** the user chooses delete and confirms the
   confirmation dialog, **Then** all selected companies and their associated enrichment data are
   deleted together and unselected companies remain unchanged. Cancelling the dialog deletes
   nothing. If any selected company has pending or running enrichment, the deletion is rejected and
   none of the selected companies is deleted.

---

### User Story 2 - Add and Enrich a Company (Priority: P1)

An authenticated sales user creates a company from its name and any known website or LinkedIn URL.
Enrichment runs without holding the initiating request open. The user can observe overall and
source-level progress, retain useful partial results, retry failures, and receive an AI-generated
opportunity assessment after eligible enrichment work completes.

**Why this priority**: Turning a minimally described prospect into actionable sales context is the
primary business value of the product.

**Independent Test**: Create one company, run controlled source and AI outcomes, query status while
work is active, and inspect the final or partial company record.

**Acceptance Scenarios**:

1. **AC-006 / FR-005, FR-028** — **Given** a blank or whitespace-only company name, **When** a manual
   company is submitted, **Then** no company is created and a documented validation error identifies
   the name requirement.
2. **AC-007 / FR-005, FR-006** — **Given** a non-empty company name with optional website and
   LinkedIn values, **When** the record is accepted, **Then** the company is persisted and the
   initiating operation returns an identifier and initial enrichment status without waiting for
   enrichment completion. Before submission, a supplied website must be a complete HTTP(S) URL on
   a syntactically valid public hostname, while a supplied LinkedIn value must use `linkedin.com` or
   `www.linkedin.com` and contain `/company/{slug}`; regional subdomains are invalid. Runtime
   unavailability, including HTTP 404,
   is reported as a source failure during asynchronous enrichment rather than pre-submit validation.
3. **AC-008 / FR-006, FR-011, FR-031** — **Given** an accepted company whose enrichment work is
   running, **When** status is queried, **Then** the response distinguishes PENDING, ENRICHING, DONE,
   and FAILED; a run with at least one COMPLETED data source and valid opportunity analysis becomes
   DONE, while a run with no COMPLETED data source, including a name-only run, or unsuccessful
   opportunity analysis becomes FAILED.
4. **AC-009 / FR-011** — **Given** enrichment work with multiple sources, **When** source status is
   queried during and after processing, **Then** every source reports WAITING, CRAWLING, COMPLETED,
   FAILED, or SKIPPED and a failed source includes a non-secret diagnostic.
5. **AC-010 / FR-012, FR-016** — **Given** one source succeeds and a later source fails, **When** the
   job reaches a terminal state, **Then** all successful fields and provenance remain saved, the
   failed source is marked failed, and successful data is not removed or overwritten by the failure.
6. **AC-011 / FR-017** — **Given** a terminal job with one or more FAILED sources and preserved
   successful source snapshots, or a configured source target that changed, **When** an authenticated
   user selects eligible sources to retry, **Then** a child retry job is created, the original job
   remains unchanged, only the selected changed-target or latest-FAILED
   sources are fetched, successful snapshots are referenced without refetching or mutation, and the
   previous canonical data and valid assessment remain active while retry work runs.
7. **AC-012 / FR-012, FR-013** — **Given** an accessible company website with supported public home,
   about, careers, contact, or sitemap-discoverable content, **When** website enrichment runs,
   **Then** supported company, classification, technology, contact, and hiring data are normalized
   into the company record with source provenance, using homepage-first discovery plus internal-link
   and sitemap expansion when available.
8. **AC-013 / FR-012, FR-014** — **Given** an available and authorized LinkedIn access method,
   **When** LinkedIn enrichment succeeds, **Then** available company description, industry,
   employee count and contacts are normalized with LinkedIn provenance, recent posts are stored as
   signals rather than canonical company fields, and
   throttling respects the job deadline instead of waiting past it.
9. **AC-014 / FR-015** — **Given** accessible careers or public-news content containing a recent
   business or hiring signal, **When** the applicable source succeeds, **Then** the signal is stored
   with its type, date when known, content, verification state when known, and source provenance.
10. **AC-015 / FR-018, FR-019** — **Given** eligible enriched company data and a captured opportunity
    prompt, **When** opportunity analysis succeeds, **Then** every saved AI-assessment and
    synthesized-context value is the validated provider result derived from that prompt and the
    collected evidence rather than an application-defined scoring or conclusion rule; the result
    contains a fit score from 0 through 100, a required unique `opportunityTypes` array that may be
    empty and, if non-empty, contains only approved values, a HIGH/MEDIUM/LOW/UNKNOWN budget signal,
    and a call brief. Each populated field has a verification status, confidence, reason, and only
    references evidence supplied to the analysis. Each supported reason identifies concrete facts,
    explains how they support the conclusion, qualifies material uncertainty, and cites multiple
    relevant independent source snapshots when available; background content is synthesized rather than
    copied, `background.summary` is no longer than 500 characters, and an empty opportunity array or
    UNKNOWN budget signal is valid and does not trigger retry. Every human-readable generated value
    is written in Vietnamese; JSON keys, identifiers, evidence references, enum tokens, proper names,
    and technical terms remain unchanged when required for correctness.
11. **AC-016 / FR-018, FR-020** — **Given** AI output that is not valid JSON, violates its declared
    structure, has an out-of-range fit score, contains duplicate or unsupported opportunity types, or
    contains another unsupported required value or an evidence reference absent from the analysis
    input, **When** it is validated, **Then** it is not saved as
    valid opportunity data and its failure is observable without losing successful source data;
    `opportunityTypes: []` alone is not a validation failure.
12. **AC-017 / FR-021, FR-022** — **Given** an enrichment result with some unavailable fields,
    **When** company detail is retrieved, **Then** every approved company-data field is represented,
    missing fields are distinguishable from present values, and source, signal, and contact
    collections remain available. For an AI field with saved evidence, activating its verification
    control reveals status, confidence, reason, and resolvable cited sources without changing the
    approved section order; legacy fields without saved evidence do not fabricate a verification.
13. **AC-045 / FR-012, FR-013, FR-021, FR-033** — **Given** a Website crawl completes and its captured
    corpus contains public financial evidence, **When** the post-crawl financial pass runs, **Then**
    canonical financial values are populated only from validated extraction output, every populated
    value has provenance, retry uses the saved Website corpus without refetching, and failure does
    not remove or corrupt successful source, contact, signal, or AI data.
14. **AC-036 / FR-013, FR-014, FR-015, FR-016, FR-033** — **Given** multiple sources return different
    values for an overlapping field, **When** the company record is resolved, **Then** website data
    is canonical for company contact, description, and technology fields; LinkedIn data is canonical
    for industry, employee count, and contacts; LinkedIn posts, careers, and news write signals; AI
    writes only AI assessment and synthesized-context fields; a non-preferred source supplies a value
    only when the preferred source has none; and provenance from every contributing source remains
    available.
15. **AC-038 / FR-017, FR-020, FR-031** — **Given** source collection succeeded but AI reached
    terminal failure after automatic retries, **When** an authenticated user requests AI-only retry,
    **Then** a new AI analysis attempt is created against the same job and successful source
    snapshots and the same immutable prompt snapshot already captured by that job, no data source is
    refetched, the failed attempt remains in history, and only valid new output is promoted.
16. **AC-039 / FR-017, FR-020** — **Given** a manual AI-only retry and a previously valid assessment,
    **When** the new AI attempt fails, **Then** the failed attempt and safe reason are observable while
    the previously valid assessment remains active and no source or canonical value is changed.
17. **AC-040 / FR-017, FR-031, FR-033** — **Given** a child failed-source retry job produces useful
    new source data, **When** analysis over reused successful snapshots plus the new snapshot returns
    valid structured output, **Then** canonical values change only under the approved precedence
    rules, the new assessment is promoted atomically, and original job data and provenance remain.
18. **AC-041 / FR-017, FR-031** — **Given** a child failed-source retry job whose selected sources all
    fail, produce no useful new data, or whose required re-analysis fails, **When** the child job
    terminates, **Then** the prior canonical data and assessment remain active and every retry source
    and AI attempt remains queryable for audit.
19. **AC-042 / FR-014, FR-016** — **Given** multiple workers can issue LinkedIn requests, **When**
    LinkedIn collection runs, **Then** PostgreSQL-coordinated throttling enforces the configured shared
    maximum concurrency and minimum request interval, honors a valid `Retry-After` after HTTP 429,
    stops at the configured retry limit, and exhausts only the LinkedIn source without changing other
    successful source data.
20. **AC-046 / FR-016.1** — **Given** completed source snapshots and missing or malformed canonical
    fields, **When** optional LLM Recovery runs, **Then** it receives sanitized raw and normalized
    evidence, persists only schema-valid supported values with `LLM_RECOVERY` provenance, and may
    correct an existing mapped value only from that evidence; if recovery fails, the safe failure is
    logged and opportunity analysis continues without discarding any source data.

---

### User Story 3 - Import a Prospect List (Priority: P1)

An authenticated sales user uploads a CSV containing company seed data. The system validates the
file and presents a preview classifying every parseable row as valid, invalid, or duplicate, with
reasons for invalid and duplicate rows. No company is created until the user confirms; confirmation
creates only the valid rows.

**Why this priority**: Bulk prospect ingestion is required for the business team to manage more than
one company at a time.

**Independent Test**: Submit a controlled CSV containing valid, invalid, and duplicate rows, verify
the complete preview, confirm the import, and verify that only valid rows create companies.

**Acceptance Scenarios**:

1. **AC-018 / FR-007, FR-028** — **Given** a file that is not parseable as CSV or omits any required
   `name`, `website`, or `linkedin` header, **When** it is uploaded, **Then** no record is created from
   unreadable content and a documented validation error identifies the file-level problem.
2. **AC-019 / FR-007, FR-008** — **Given** a parseable CSV containing valid, invalid, and duplicate
   rows, **When** validation finishes, **Then** the preview contains every parseable row, labels each
   row VALID, INVALID, or DUPLICATE, and gives the row number and reason for every INVALID or
   DUPLICATE result in Vietnamese; invalid website and LinkedIn values follow the same syntax rules
   as manual creation; no company has been created.
3. **AC-020 / FR-007, FR-008, FR-010** — **Given** a preview containing at least one valid row,
   **When** the authenticated user selects and confirms preview rows, **Then** VALID rows are selected
   by default, INVALID and DUPLICATE rows cannot be selected, only selected VALID rows create
   companies, their supported supplied fields are preserved, and every unselected, INVALID, or
   DUPLICATE row creates nothing.
4. **AC-043 / FR-010, FR-019, FR-025** — **Given** imported `budgetSignal` values, **When** rows are
   confirmed and later retrieved, **Then** HIGH, MEDIUM, LOW, and UNKNOWN are stored and returned with
   imported origin/provenance. AI output also accepts UNKNOWN when evidence is insufficient, records
   AI origin, and does not retry solely because of that value.
5. **AC-021 / FR-009** — **Given** an existing company or an earlier valid row in the shared
   workspace, **When** a manual submission or CSV row matches its normalized website, or if no
   website matches then its normalized LinkedIn URL, or if neither URL matches then its normalized
   name, **Then** manual creation is rejected with a documented conflict and the CSV preview labels
   the row DUPLICATE with its reason; confirmation never creates a second company.
6. **AC-022 / FR-010** — **Given** valid rows created after confirmation, **When** the import
   completes, **Then** each company remains PENDING and no enrichment starts until an authenticated
   user explicitly requests it.
7. **AC-035 / FR-007, FR-010** — **Given** a completed preview, **When** the user does not confirm or
   cancels the import, **Then** no company from that preview is created.

---

### User Story 4 - Review Company and Contact Intelligence (Priority: P1)

An authenticated sales user opens a company to review its complete expected data, opportunity
assessment, source outcomes, recent signals, and contacts. The user can then inspect a contact's
sales-relevant information.

**Why this priority**: Enriched data creates value only when the sales team can retrieve it in the
shape required by the existing frontend flow.

**Independent Test**: Load a fixture containing complete, partial, and missing enriched data and
verify company and contact detail responses.

**Acceptance Scenarios**:

1. **AC-023 / FR-021, FR-025** — **Given** known additional CSV fields, **When** a row is imported and
   Company Detail is retrieved, **Then** those fields are preserved without data loss and returned by
   the backend through `additionalFields`, including normalized `apolloLists` for input header
   `apolloLists;`; frontend rendering is outside the MVP.
2. **AC-024 / FR-021, FR-025** — **Given** unknown future CSV columns or a company with no additional
   values, **When** import and Company Detail retrieval complete, **Then** unknown columns round-trip
   through a generic key-value `additionalFields` object and an empty object is valid, without
   database schema-specific fields or frontend changes.
3. **AC-025 / FR-023** — **Given** a stored contact and a valid completed AI analysis, **When** contact detail is retrieved, **Then** the
   response includes the contact's name, title, LinkedIn URL when available, predicted email when
   available and explicitly labeled as predicted, decision-making role when available, and the
   evidence-grounded AI-generated approach recommendation linked to its analysis attempt. Before a
   valid recommendation exists, the approach value is empty rather than synthesized by the frontend.
4. **AC-026 / FR-019, FR-021** — **Given** a valid saved opportunity assessment, **When** company
   detail is retrieved, **Then** fit score, the possibly empty opportunity-types array, budget signal,
   and call brief are available through the backend contract.
5. **AC-037 / FR-011, FR-022** — **Given** mixed source outcomes, **When** company detail or job status
   is retrieved, **Then** each source includes its address or identifier, source type, WAITING,
   CRAWLING, COMPLETED, FAILED, or SKIPPED status as applicable, and non-secret failure detail when
   failed.
6. **AC-047 / FR-022** — **Given** a company has recent signals, **When** Company Detail is displayed,
   **Then** every signal card shows its type and observation date, its summary, and its source URL
   when available; when no signals exist, the approved empty state remains visible.

---

### User Story 5 - Configure Opportunity Analysis (Priority: P2)

An authenticated internal user retrieves, edits, and saves the opportunity-analysis prompt, or
restores the supplied default. Saved changes affect later opportunity analyses rather than rewriting
historical results.

**Why this priority**: Configurable analysis is mandatory, but the core enrichment and review journey
can be demonstrated with the default prompt.

**Independent Test**: Save a changed prompt, run a later analysis that receives that prompt, restore
the default, and confirm an already stored assessment is unchanged.

**Acceptance Scenarios**:

1. **AC-027 / FR-018, FR-024** — **Given** an enrichment starts with prompt P1, **When** an
   authenticated user saves prompt P2 before that run reaches opportunity analysis, **Then** the
   active run uses its captured P1, runs started after the save use P2, and earlier saved assessments
   remain unchanged.
2. **AC-028 / FR-024** — **Given** a modified prompt, **When** restore-default is requested, **Then**
   a new active prompt version is created by copying the immutable system default, subsequent jobs
   use that new version, and neither the immutable default nor prior prompt versions are modified.

---

### Cross-Cutting Acceptance Criteria

1. **AC-029 / FR-026, FR-028** — For every exposed backend operation, contract verification confirms
    accepted inputs and success responses plus applicable errors: an unreadable request container or
    file syntax uses 400; schema-invalid JSON, invalid UUID path parameters, and invalid typed fields
    use 422 under the documented convention; unauthenticated access uses 401, insufficient
   permission uses 403 when an operation has such a permission check, missing resources use 404,
   invalid resource state uses 409, unexpected synchronous failures use 500, and unavailable required
   database, queue, AI, or external dependency uses 503. Background source or AI failure after a job
   is accepted is exposed through job/source/AI-attempt status and is not converted into a later HTTP
   error for the initiating request. Invalid input never reaches business processing.
2. **AC-030 / FR-012** — Contract tests can exercise each external-source adapter independently using
   provider-shaped success, rate-limit, blocked, and failure responses while enrichment consumers
   continue to receive the same internal source-result form.
3. **AC-031 / FR-027** — Repository and captured application, worker, test, and build logs contain no
   committed or emitted real secrets, credentials, cookies, tokens, or API keys; configured redaction
   replaces sensitive values.
4. **AC-032 / FR-029** — Starting the documented MVP through Docker Compose makes all required backend
   capabilities available, and the documented end-to-end add/enrich/review journey completes without
   installing service dependencies directly on the host.
5. **AC-033 / FR-030** — Every acceptance criterion in this specification has at least one automated
   test, and all such tests pass before the related requirement is marked complete.
6. **AC-034 / FR-032** — **Given** two authenticated accounts in the internal workspace, **When** one
   account creates a company or saves the opportunity prompt, **Then** the other account can retrieve
   that same company and current prompt without a separate account-owned copy.
7. **AC-048 / FR-035** — **Given** manual creation has already queued an INITIAL job whose status is
   PENDING, **When** Company Detail first loads, **Then** it exposes and displays active progress and
   does not display the `Enrich ngay` action.
8. **AC-049 / FR-035** — **Given** source and AI attempts are running or terminal, **When** Company
   Detail polls progress, **Then** every displayed stage derives from persisted attempt/job state and
   uses the prototype waiting, spinning active, green completed, red failed, or skipped treatment.
9. **AC-050 / FR-036** — **Given** a populated or empty editable non-AI company field, **When** the
   user edits it and selects Apply, **Then** valid data is stored and returned with MANUAL provenance;
   selecting Cancel makes no request and leaves the value unchanged.
10. **AC-051 / FR-036** — **Given** an invalid manual value or an identity change matching another
    company, **When** the update is submitted, **Then** the API returns the documented validation or
    conflict error without partially changing the company.
11. **AC-052 / FR-037** — **Given** a company has a COMPLETED source and no active job, **When** the
    user requests `Chạy lại AI`, **Then** an AI_RETRY child job is queued and no source attempt or
    outbound source request is created.
12. **AC-053 / FR-037** — **Given** company information has been manually changed after enrichment,
    **When** AI_RETRY is processed, **Then** its immutable input contains those latest stored values;
    fields from the previous AI assessment are not treated as input evidence and an explicit manual
    value takes precedence over conflicting older crawled or imported representations;
    the previous assessment remains visible until a new valid assessment is promoted and remains
    unchanged if retry fails.
13. **AC-054 / FR-038** — **Given** Company Detail shows Website, LinkedIn, Careers and News source
    targets, **When** an authenticated user edits or fills a target and selects Apply, **Then** the
    validated target is stored with MANUAL provenance and immediately returned; Cancel stores nothing.
14. **AC-055 / FR-038** — **Given** source targets were corrected or the latest enrichment failed,
    **When** the user selects `Retry enrich`, **Then** a new INITIAL job and new immutable source
    attempts use the current targets without mutating prior jobs or attempts.
15. **AC-056 / FR-038** — **Given** at least one source succeeds while another source fails, **When**
    enrichment finishes, **Then** the failing source is `FAILED` with its reason, the successful
    source data remains stored, and valid AI output may still make the overall job `DONE`.
16. **AC-057 / FR-038** — **Given** a Company Detail field has no value, **Then** it displays
    `Chưa có — sẽ được enrich`; recent signals use the prototype tag-plus-text row and its approved
    empty state without an added card, date, or source-link presentation.

### Edge Cases

- Registration or login input is missing, malformed, does not use the exact `@hilab.asia` domain,
  uses an already registered email, or uses invalid credentials.
- An unauthenticated or logged-out caller requests protected company, enrichment, contact, import, or
  prompt data.
- A manual company name is blank; a website or LinkedIn value is malformed; or the record contains a
  name but no source URL.
- A CSV is empty, unreadable, malformed, missing required headers, contains blank values, contains
  repeated rows, or contains a mix of valid and invalid rows.
- Two records have different names but the same website or LinkedIn identity, or the same name but
  different website and LinkedIn identities.
- Enrichment is requested while the company is already being enriched.
- A source is unavailable, blocked, rate-limited, times out, returns malformed data, or returns a
  value that conflicts with another source; conflicting values follow the fixed field-ownership rule
  while retaining provenance.
- One source fails after another source has already saved data; all sources fail; or a retry fails
  again.
- An original job is DONE while an optional source is FAILED; retrying that source creates a child
  job and never reopens or mutates the original job or its successful source snapshots.
- A failed-source retry returns useful new data, returns no useful new data, or fails; the previous
  valid assessment and canonical projection remain active until valid replacement analysis is
  atomically promoted.
- Source collection succeeds but AI analysis exhausts automatic retries; a manual AI-only retry
  creates a new analysis attempt from the saved snapshots and does not issue outbound source calls.
- A field is absent, explicitly empty, estimated, unverified, manually edited, or supported by more
  than one source.
- AI analysis is unavailable or returns malformed JSON, missing fields, an out-of-range score, or an
  unsupported category. An empty `opportunityTypes` array remains valid, while a duplicate or
  unsupported array value is invalid.
- Multiple workers request LinkedIn concurrently, or LinkedIn responds with 429 and either a valid
  or invalid `Retry-After`; shared throttling and bounded retries apply without changing other source
  results.
- A saved prompt is empty or malformed, or changes while an enrichment job is already running; an
  active job continues with the prompt captured when it started.
- A company has no contacts or signals, or a contact lacks LinkedIn, predicted email, or a determined
  decision-making role.

## Requirements *(mandatory)*

### Business Objective

Provide HiLab's internal sales team with a backend MVP that turns manually entered or CSV-imported
company seeds into traceable company intelligence and a structured assessment of potential HiLab
  service opportunities. The MVP must support the documented backend journeys while fitting exactly
  two developers working for five working days.

### Actors

- **Internal Sales User**: Registers, signs in, manages the prospect list, starts or observes
  enrichment, reviews company and contact intelligence, and configures the opportunity prompt.
- **External Public Data Source**: Supplies company, careers, news, or signal data and can succeed,
  throttle, block, or fail independently.
- **LinkedIn Data Source**: Supplies company, contact, and recent-post information using authorized
  access supplied to the MVP.
- **Opportunity Analysis Provider**: Produces structured opportunity-assessment data from enriched
  company context and the active prompt; the RFP explicitly permits either a live provider or a mock.

### Functional Requirements

- **FR-001**: The system MUST allow account registration and login only with a syntactically valid
  email address using the exact `@hilab.asia` domain and a password that passes documented input
  validation. Registration MUST NOT require an invitation code or prior account approval.
- **FR-002**: The system MUST allow registered users to sign in with email and password, maintain a
  basic authenticated session, and sign out. OAuth is not required.
- **FR-003**: The system MUST restrict company, import, enrichment, contact, and prompt operations to
  authenticated users.
- **FR-004**: The system MUST return a company list containing name, website when present, industry
  when present, employee count when present, overall enrichment status, and fit score when present.
- **FR-005**: The system MUST allow manual company creation with a required non-empty name and optional
  website and LinkedIn values. A supplied website MUST be a complete HTTP(S) URL with a syntactically
  valid public hostname and no embedded credentials. A supplied LinkedIn URL MUST use `linkedin.com`
  or `www.linkedin.com` and contain `/company/{slug}`; regional subdomains MUST be rejected. These
  pre-submit rules validate URL shape;
  page existence and access are determined asynchronously by the applicable source adapter.
- **FR-006**: An accepted manual company MUST initiate asynchronous enrichment automatically and MUST
  return control with a company identifier and queryable status before enrichment completes.
- **FR-007**: The system MUST accept CSV uploads whose minimum headers are `name`, `website`, and
  `linkedin`, validate the file, and return a preview before creating any company. The preview MUST
  include every parseable row and classify it as VALID, INVALID, or DUPLICATE.
- **FR-008**: The system MUST report the source row number and reason for every INVALID or DUPLICATE
  preview row in Vietnamese. Website and LinkedIn cells MUST use the same URL-shape validation as
  manual creation. The RFP does not state whether any row value other than name is mandatory.
- **FR-009**: Within the shared workspace, the system MUST detect duplicates in this priority order:
  normalized website, normalized LinkedIn URL when no website matches, then normalized name when
  neither URL matches. Comparison MUST trim surrounding whitespace and compare case-insensitively;
  URL comparison MUST also ignore `http` versus `https`, a leading `www.`, query and fragment parts,
  and trailing slashes. Manual duplicates MUST be rejected with a documented conflict. Duplicate CSV
  rows MUST be skipped and reported, including duplicates of existing records and later repetitions
  of an earlier accepted row in the same file. Duplicate input MUST NOT merge or overwrite data.
- **FR-010**: The system MUST create no imported companies until an authenticated user confirms a
  completed preview. Every VALID row MUST be selected by default, while INVALID and DUPLICATE rows
  MUST be unselected and non-selectable. The user MAY deselect any VALID row before confirmation.
  Confirmation MUST create only selected rows classified VALID and MUST preserve their supported
  supplied fields. Unselected, INVALID, and DUPLICATE rows MUST NOT create companies. If the user
  does not confirm or cancels, no row from the preview is created. Successfully
  imported companies MUST remain PENDING until an authenticated user explicitly requests enrichment.
- **FR-011**: The system MUST expose queryable overall enrichment state and per-source state. Source
  state MUST distinguish WAITING, CRAWLING, COMPLETED, FAILED, and SKIPPED; an overall record MUST support
  PENDING, ENRICHING, DONE, and FAILED values as defined by the approved completion policy.
- **FR-012**: Every external data source MUST be accessed through a source adapter contract that
  isolates source-specific authentication, rate limits, retries, result mapping, and errors.
- **FR-013**: Website enrichment MUST collect available supported data from the company home page,
  about content, and careers content, including description, industry, keywords, technologies, and
  hiring information, with source provenance. The adapter MUST follow internal links on the same
  domain for about/careers-style pages and MAY fall back to a headless browser when the page is
  heavily client-rendered or otherwise sparse.
- **FR-014**: LinkedIn enrichment MUST collect available company description, employee count,
  industry, contacts, and actor-provided recent posts using authorized access; recent posts MUST be
  stored as signals rather than canonical company fields. It MUST apply rate limiting, retries,
  and explicit handling of blocked access. LinkedIn outbound concurrency and minimum request interval
  MUST be configurable and shared across workers, with defaults of one concurrent request and five
  seconds between request starts. HTTP 429 MUST honor a valid `Retry-After`; automatic attempts MUST
  stop at the configured limit, default three, and exhaustion MUST fail only the LinkedIn source. The
  adapter MUST stop waiting if the job deadline would expire before a throttle lease can be acquired.
- **FR-015**: The system MUST collect supported recent hiring and business signals from applicable
  careers and public-news sources and retain their source provenance.
- **FR-016**: A source failure MUST be recorded independently and MUST NOT discard or overwrite data
  successfully saved from another source.
- **FR-016.1**: After source merge, the system MAY run best-effort LLM Recovery over sanitized raw and
  normalized snapshots from completed sources, including LinkedIn. Recovery MAY fill a missing
  canonical field or correct a mapped value only when the supplied evidence supports the change,
  MUST record changed fields with `LLM_RECOVERY` provenance, and MUST NOT block subsequent opportunity
  analysis when recovery times out, reaches quota, returns invalid output, or otherwise fails.
- **FR-017**: The system MUST allow authenticated failed-source and AI-only retries while retaining
  prior successful data and attempt history. Retrying sources from any terminal job, including a DONE
  job with optional FAILED sources, MUST create a child job linked to the original; the original job
  and successful source snapshots MUST remain immutable, and only explicitly selected sources whose
  latest attempt is FAILED or whose configured target changed may be fetched. The child MUST reuse
  unchanged successful snapshots. AI MUST run only when a retried
  source produces useful new data. "Useful new data" means that, after deterministic normalization,
  the retried COMPLETED snapshot contains at least one non-empty supported field, contact, signal, or
  evidence item that is not already present in the effective reused inputs. Changes only to timestamps,
  ordering, raw formatting, or unsupported/noise keys are not useful. Until valid new output exists,
  prior canonical values and the prior
  valid assessment remain active. Failure, no useful data, or invalid re-analysis MUST leave those
  prior projections unchanged. Every original sanitized raw source snapshot, normalized snapshot,
  and provenance record MUST remain preserved. After source collection succeeds but AI reaches terminal failure, a
  manual AI-only retry MUST create a new auditable AI attempt linked to the relevant job, reuse
  successful snapshots and that job's immutable prompt snapshot, and MUST NOT refetch any data source
  or resolve a newer active prompt. Only valid output may be promoted.
- **FR-018**: Each INITIAL or SOURCE_RETRY job MUST capture the current configurable prompt when that
  job is created. A source-retry child therefore captures the prompt active at child creation without
  changing its parent's snapshot. A manual AI-only retry is not a new job and MUST reuse the relevant
  job's captured prompt snapshot.
  After enrichment reaches the analysis point defined by the approved completion policy, the system
  MUST submit enriched company context and that captured prompt for opportunity analysis, require
  structured JSON output, and validate it before saving or downstream use. The captured prompt and
  collected evidence MUST be the sole sources of semantic business judgment for all AI-assessment
  and synthesized-context fields. The application MUST NOT calculate or substitute fixed fit scores,
  opportunity selections, budget conclusions, assessment text, or synthesized context. Schema and
  validation rules MAY constrain output shape, supported enum vocabulary, uniqueness, safe lengths,
  evidence-status semantics, and references to supplied source snapshots. They MUST NOT introduce
  scoring criteria or business conclusions.
- **FR-019**: A valid opportunity assessment MUST contain a fit score from 0 through 100, a required
  `opportunityTypes` array, a budget signal of `HIGH`, `MEDIUM`, `LOW`, or `UNKNOWN`, and a call brief. The array
  MAY be empty to mean no suitable opportunity and an empty array MUST NOT trigger retry. If non-empty,
  values MUST be unique and limited to `STAFF_AUG`, `AI_PLATFORM`, `PROJECT_BASED`, and
  `SOLUTION_PARTNER`; `NO_FIT`, duplicates, and any unsupported value are invalid. Imported company
  data and AI output MAY store budget signal `UNKNOWN`; for AI it means that collected evidence is
  insufficient and MUST NOT trigger retry. Origin plus provenance MUST distinguish imported from
  AI-generated values. Every populated AI output field MUST include a reason, confidence, evidence
  status, and references limited to evidence supplied to that analysis; UNKNOWN evidence has no
  references and zero confidence. A supported reason MUST identify concrete facts, explain their
  relationship to the conclusion, qualify material uncertainty, and cite multiple relevant
  independent evidence snapshots when available without citation padding. AI-generated background values MUST
  distill supported evidence rather than copy long source content; `background.summary` MUST NOT
  exceed 500 characters, and unsupported optional values MUST remain null rather than be fabricated.
  Every human-readable generated value MUST be Vietnamese even when the source evidence or editable
  business prompt is in another language. JSON keys, identifiers, evidence references, and enum
  tokens MUST remain contract-compatible; proper names and technical terms MAY remain untranslated.
- **FR-020**: Malformed or schema-invalid AI output MUST NOT be saved as valid enrichment data and
  MUST be recorded as a distinct immutable AI attempt failure without deleting successful source
  results or replacing a previously valid assessment.
- **FR-021**: Company detail MUST make every approved company-data field available and MUST
  distinguish unavailable fields from fields with values. For AI-generated fields with saved field
  evidence, the user MUST be able to open the verification status, confidence, reason, and cited
  source links without changing the approved Company Detail section order. Internal evidence
  identifiers such as `company-current:{id}:{timestamp}` MUST NOT be rendered to the user.
- **FR-022**: Company detail MUST include source outcomes, recent signals, and contacts associated
  with the company. The Company Detail UI MUST render each signal as a compact card containing its
  type and observation date, summary, and source URL when available, while preserving an empty state
  when no signals exist.
- **FR-023**: Contact detail MUST include name, title, LinkedIn when available, predicted email when
  available and explicitly marked as predicted, and decision-making role when available. When contact
  data is supplied to a valid AI analysis, the AI MUST generate exactly one evidence-grounded approach
  recommendation for each real supplied contact. It MUST preserve the contact identifier, MUST NOT
  invent contacts or personal facts, and the frontend MUST display the saved result rather than a
  hard-coded fallback. The recommendation is promoted only with valid structured AI output.
- **FR-024**: The system MUST allow authenticated retrieval, editing, saving, and restoration of the
  opportunity-analysis prompt. A saved prompt MUST apply only to enrichment runs started after the
  save. It MUST NOT change the prompt captured by an active run or silently rewrite stored historical
  assessments. The system default prompt MUST remain immutable; restoration MUST create and activate
  a new version copied from that default while preserving all prompt-version history.
- **FR-025**: The mandatory MVP Company Detail backend contract MUST expose typed RFP Section 3
  canonical fields and a generic key-value `additionalFields` object. Known additional CSV fields and
  unknown future headers MUST be imported, stored, and returned without data loss when supplied;
  `additionalFields` MAY be empty. Input header `apolloLists;` MUST normalize to `apolloLists`.
  Apollo/account fields are passive imported data and MUST NOT introduce Apollo synchronization or
  API integration. Rendering canonical or additional fields in a frontend is outside this MVP.
- **FR-026**: All backend capabilities required by these journeys MUST be available through a
  documented API contract suitable for the existing frontend.
- **FR-027**: Secrets, credentials, session cookies, tokens, and API keys MUST NOT be committed or
  logged; configuration examples MUST use placeholders and runtime logs MUST redact sensitive values.
- **FR-028**: Every API input MUST be validated before business processing, and API documentation MUST
  define accepted inputs, success results, applicable 400/422, 401, 403, 404, 409, 500, and 503 status
  codes, and a consistent error response shape. Background failures after asynchronous acceptance
  MUST be exposed by status resources rather than retroactively changing the initiating HTTP response.
- **FR-029**: The complete MVP MUST run through Docker Compose with documented startup and environment
  configuration and without requiring service dependencies to be installed on the host.
- **FR-030**: Every acceptance criterion MUST have at least one corresponding automated test.
- **FR-031 — Authoritative Consolidation**: This requirement is the authoritative consolidated
  completion and trigger policy for FR-006, FR-011, FR-016, and FR-017. Manual company creation MUST
  start enrichment automatically; imported companies MUST
  remain PENDING until explicitly started. A provided website MUST trigger an available website
  attempt and a provided LinkedIn URL MUST trigger an available LinkedIn attempt. Careers and public
  news are best-effort sources. A name-only company MUST still be created and its automatic run MUST
  end FAILED because no source address is available. A run MUST end DONE when at least one attempted
  data source is COMPLETED and opportunity analysis returns valid output, even if other sources fail.
  It MUST end FAILED when no data source is COMPLETED or opportunity analysis fails validation or cannot
  complete. A source uses COMPLETED for successful terminal state; DONE is reserved for the overall
  job. A DONE job MAY contain optional FAILED sources. A source-retry child with a valid baseline
  assessment MAY instead end DONE with `NO_CHANGE` when a selected source is COMPLETED but produces no
  useful new data, because the baseline analysis remains the valid active result; without such a
  baseline, no-useful-data ends FAILED. Source retries create child jobs; AI-only retry
  creates a new analysis attempt without source refetch. In every case, successful source data,
  original job history, provenance, canonical data, and any prior valid assessment remain protected
  until a valid replacement is atomically promoted.
- **FR-032**: All authenticated users MUST use one shared internal workspace. Company records and the
  saved opportunity-analysis prompt MUST be shared rather than isolated per account.
- **FR-033**: Conflicting source values MUST follow fixed field ownership. Website data MUST take
  precedence for company contact, description, and technology fields. LinkedIn data MUST take
  precedence for industry, employee count, contacts, and recent posts. Careers and public-news
  sources MUST write only signals. Opportunity analysis MUST write only AI assessment and
  synthesized-context fields. A non-preferred source MAY fill an owned field only when the preferred
  source has no value. The system MUST retain provenance for every contributing source regardless of
  which value becomes canonical.
- **FR-034**: An authenticated user MUST be able to select one or more companies from the company
  list and request their deletion. The system MUST require an explicit confirmation or cancellation
  choice before deletion. Confirmation MUST atomically delete the selected company records and their
  associated enrichment data without changing unselected companies. Cancellation MUST preserve all
  data. A group containing a company with pending or running enrichment MUST be rejected without
  partially deleting the group.
- **FR-035**: Company Detail MUST expose the latest enrichment job, its job type/status, and latest
  AI-attempt status. A manually created company with an automatically queued PENDING job MUST be
  presented as processing immediately rather than as eligible for another initial enrichment. The
  UI MUST render actual source and AI states as waiting, active, completed, failed, or skipped using
  the prototype progress-panel visual language.
- **FR-036**: An authenticated user MUST be able to partially update typed non-AI company information,
  including filling currently empty values. Each changed field MUST be validated, stored with MANUAL
  provenance, and returned immediately by Company Detail. Identity-field changes MUST re-run the
  approved duplicate checks. Company Detail MUST provide per-field edit controls with explicit Apply
  and Cancel actions. AI assessment and synthesized-context fields remain prompt-generated and are
  not manually editable through this operation.
- **FR-037**: After a company has at least one COMPLETED source attempt, an authenticated user MAY
  request AI-only reanalysis whenever no other enrichment job is active. Each request MUST create an
  auditable AI_RETRY child job, MUST NOT refetch an external source, MUST resolve the active prompt at
  request time, and MUST snapshot the latest stored factual canonical, additional, contact, and signal
  data when processing starts. Prior AI assessment/projection fields MUST NOT be reused as evidence;
  saved manual values MUST take precedence over conflicting older representations. A prior valid
  assessment MUST remain active until valid replacement output is promoted; a failed retry MUST leave
  it unchanged.
- **FR-038**: Company Detail MUST expose and allow manual Apply/Cancel editing of the effective
  Website, LinkedIn, Careers, and News crawl targets. Website and LinkedIn remain canonical identity
  fields; Careers and News overrides MUST be stored separately from imported `additionalFields`.
  When no job is active, a user MAY queue a new full enrichment job after correcting a target or after
  failure. Each run MUST create new source attempts, retain prior audit history, mark each failed
  source independently, and preserve data from successful sources. Company Detail empty factual
  values and recent-signal presentation MUST follow the prototype wording and structure.

### Approved Enrichment State Model

This state model is authoritative for FR-017, FR-031, AC-011, and all retry criteria:

- **Original enrichment job**: `PENDING → ENRICHING → DONE | FAILED`, with the sole recovery transition
  `FAILED → DONE` after a valid manual AI-only attempt. A job becomes DONE only when at
  least one attempted source is COMPLETED and AI analysis is COMPLETED with output that passes the
  structured-output contract. Optional sources MAY be FAILED on a DONE job. No terminal original job
  is reopened for source collection; a DONE original is never mutated, and the permitted FAILED →
  DONE recovery adds audit history without changing prior attempts or snapshots.
- **Selective source-retry job**: an authenticated retry of explicitly selected sources whose latest
  attempt is FAILED or whose configured target changed creates a
  child job linked to the terminal original: `PENDING → ENRICHING → DONE | FAILED`. It fetches only
  selected eligible sources and reuses unchanged successful snapshots without modifying them. Useful new
  source data triggers AI over reused plus new snapshots. No useful new data ends DONE with
  `NO_CHANGE` only when a valid baseline assessment remains active; otherwise it ends FAILED. All
  selected sources failing or valid AI not being produced after useful data ends FAILED. The original
  remains in its terminal state throughout.
- **Current-data AI retry job**: `PENDING → ENRICHING → DONE | FAILED`. It is a child of the latest
  company job, creates no source attempt, and analyzes a snapshot of current stored company data. Its
  parent and all source snapshots remain immutable. A prior valid assessment remains active while the
  child runs and is replaced only after valid structured output is produced.
- **Individual source attempt**: `WAITING → CRAWLING → COMPLETED | FAILED`, or `WAITING → SKIPPED`.
  Only COMPLETED denotes source success. A retry creates a new attempt; it never overwrites the prior
  attempt or raw snapshot.
- **AI analysis attempt**: `WAITING → RUNNING → COMPLETED | FAILED`. Automatic retries, manual AI-only
  retries, and source-retry analysis are distinct auditable attempts. Manual AI-only retry adds an AI
  attempt to the relevant job and MUST NOT create a source attempt or refetch a source.
- **Assessment promotion**: the previous valid assessment and canonical data remain active while any
  retry runs. A new assessment/canonical projection is promoted only after valid structured output.
  Retry failure, invalid output, or no useful new source data leaves the previous assessment and
  canonical projection unchanged. A job previously FAILED only because AI failed may become DONE
  after a valid manual AI-only attempt; a failed manual attempt leaves it FAILED.
- **Company enrichment-status projection**: before any work, a company is `PENDING`. A latest job in
  PENDING or ENRICHING state is separately exposed as active progress so a queued automatic run is
  never presented as eligible for another initial enrichment. If it has no
  active valid assessment, an accepted running INITIAL job or SOURCE_RETRY child projects `ENRICHING`;
  terminal success projects `DONE`, and terminal failure with no other active operation projects
  `FAILED`. Once a valid assessment is active, the company remains `DONE` while a source retry or
  manual AI-only retry runs, remains `DONE` if that retry fails or ends `NO_CHANGE`, and remains `DONE`
  after a valid replacement is promoted. Retry progress and failure are exposed by job, source-attempt,
  and AI-attempt resources rather than by destructively downgrading a company with a valid assessment.
- **Useful-data decision**: a retried source is useful only when its deterministic normalized supported
  content adds a non-empty field, contact, signal, or evidence item beyond the effective reused inputs.
  Timestamp-only, ordering-only, raw-formatting-only, and unsupported-key changes are `NO_CHANGE`.

### Acceptance Traceability

| Requirement | Acceptance criteria |
|-------------|---------------------|
| FR-001 | AC-001, AC-002 |
| FR-002 | AC-003, AC-004 |
| FR-003 | AC-002, AC-004 |
| FR-004 | AC-005 |
| FR-005 | AC-006, AC-007 |
| FR-006 | AC-007, AC-008 |
| FR-007 | AC-018, AC-019, AC-020, AC-035 |
| FR-008 | AC-019, AC-020 |
| FR-009 | AC-021 |
| FR-010 | AC-020, AC-022, AC-035 |
| FR-011 | AC-008, AC-009, AC-037, AC-040, AC-041 |
| FR-012 | AC-010, AC-012, AC-013, AC-030, AC-045 |
| FR-013 | AC-012, AC-045 |
| FR-014 | AC-013, AC-042 |
| FR-015 | AC-014 |
| FR-016 | AC-010, AC-042 |
| FR-016.1 | AC-046 |
| FR-017 | AC-011, AC-038, AC-039, AC-040, AC-041 |
| FR-018 | AC-015, AC-016, AC-027 |
| FR-019 | AC-015, AC-026, AC-043 |
| FR-020 | AC-016, AC-038, AC-039 |
| FR-021 | AC-017, AC-023, AC-024, AC-026, AC-045 |
| FR-022 | AC-017, AC-037, AC-047 |
| FR-023 | AC-025 |
| FR-024 | AC-027, AC-028 |
| FR-025 | AC-023, AC-024, AC-043 |
| FR-026 | AC-029 |
| FR-027 | AC-031 |
| FR-028 | AC-006, AC-018, AC-029 |
| FR-029 | AC-032 |
| FR-030 | AC-033 |
| FR-031 | AC-008, AC-022, AC-038, AC-040, AC-041 |
| FR-032 | AC-034 |
| FR-033 | AC-036, AC-040, AC-045 |
| FR-034 | AC-044 |

### Key Entities *(include if feature involves data)*

- **User Account**: An internal user's email/password identity and active session state. Multiple roles,
  team administration, and billing attributes are not part of the MVP.
- **Company**: A shared-workspace prospect record containing identity and social links; address and
  contact data; classification and size; financial data; AI assessment; synthesized background;
  enrichment status; timestamps; manual-edit indicator; and related sources, people, and signals.
- **Enrichment Run**: One auditable asynchronous job for a company. An initial or failed-source retry
  job records overall lifecycle state, timing, parent-job context, selected retry sources, prompt
  snapshot, reusable source inputs, and analysis attempts. It is never reopened for source work;
  only the documented FAILED → DONE resolution after valid manual AI-only analysis is allowed.
- **Source Attempt**: One immutable collection attempt with source type, lifecycle state, collected
  snapshot and provenance, attempt number, timing, and non-secret failure detail. Retry jobs may
  reference completed attempts from their parent without modifying them.
- **AI Analysis Attempt**: One auditable structured-output attempt linked to an enrichment run and its
  exact source/prompt inputs. Automatic, manual AI-only, and source-retry analyses remain in history;
  only a valid completed attempt may create and promote a new assessment.
- **Contact**: A person related to a company, including name, title, LinkedIn, predicted email when
  available, decision-making role when available, provenance, and optional AI-generated approach
  guidance linked to the analysis attempt that produced it.
- **Signal**: A recent hiring, funding, expansion, product, leadership, or other source-derived event,
  including type, date when known, content, verification state when known, and provenance.
- **Opportunity Assessment**: Validated analysis containing fit score, opportunity types, budget
  signal, call brief, and the wider AI assessment/context fields supported by the approved company
  data contract.
- **Opportunity Prompt**: The current editable analysis instruction and the supplied default used for
  restoration and future analyses.
- **CSV Import Result**: File-level outcome plus row-level created, rejected, or duplicate outcomes
  with row locations and reasons.

### Company Data Contract

The canonical company-detail contract is the explicitly grouped RFP Section 3 field set:

- **Identity and contact**: `name`, `website`, `linkedin`, `facebook`, `twitter`, `street`, `city`,
  `state`, `country`, `postcode`, `companyPhone`.
- **Size and classification**: `industry`, `employeeCount`, `foundedYear`, `sicCodes`, `naicsCodes`,
  `keywords`, `technologies`, `parentCompanyName`, `retailLocations`.
- **Financial**: `annualRevenueUsd`, `totalFunding`, `latestFundingRound`, `latestFundingAmount`,
  `lastRaisedAt`.
- **AI assessment**: `fitScore`, `companyStage`, `budgetSignal`, `potentialFit`, `techStack`,
  `bantTimeline`, `budgetEvidence`, `fitNote`.
- **Synthesized context**: `bgSummary`, `bgOverview`, `bgBusinessModel`, `bgMarketGrowth`, `bgTechTeam`,
  `bgTechLandscape`, `bgPainPoints`, `bgRoadmap`, `bgCallBrief`.
- **Relationships and provenance**: `sourceUrls`, `people`, `signals`.
- **Operations**: `enrichmentStatus`, `enrichedAt`, `manuallyEdited`.

Canonical fields have explicit typed storage and API representation. Non-canonical known CSV fields
(`id`, `shortDescription`, `peopleCount`, `signalCount`, `apolloRecordId`, `apolloAccountId`,
`apolloAccountStage`, `apolloAccountOwner`, and `apolloLists`) and every unknown future CSV header are
preserved in generic `additionalFields` key-value storage and returned by the Company Detail API.
The reference header `apolloLists;` is normalized to `apolloLists`. Empty additional fields are valid,
and imported values retain their original representation without requiring field-specific schema
columns. The backend guarantees storage and round-trip retrieval of additional CSV fields. Rendering
these fields in a frontend is outside the MVP scope. Apollo values are imported data only and do not
authorize or require Apollo API integration.

### Source Conflicts and Resolutions

- **CF-001 — Import enrichment trigger**: The RFP describes enrichment after company input/import but
  explicitly says only manual creation starts automatically. The prototype imports records as
  PENDING and asks the user to enrich them individually. Decision Q3 resolves this in favor of the
  prototype flow: valid imports remain PENDING until explicitly started.
- **CF-002 — Company field boundary**: The RFP says company detail shows all fields according to the
  attached CSV, but its explicit field groups and the prototype omit several CSV headers, including
  Apollo/account metadata and count fields. Revised decision Q2 makes the explicit RFP Section 3
  groups canonical typed fields. Every other known or future CSV column is preserved and returned in
  generic additional fields; no Company Detail frontend is required in this MVP.
- **CF-003 — Budget signal values**: The RFP requires AI output `HIGH`, `MEDIUM`, or `LOW`; the CSV also
  contains `UNKNOWN` and blank historical values. Imported/storage values may be `HIGH`, `MEDIUM`,
  `LOW`, or `UNKNOWN` and retain imported provenance. Structured AI output may use all four values;
  AI-generated `UNKNOWN` records AI provenance and means no supported budget conclusion was available.
- **CF-004 — Failure visibility**: The RFP and constitution require failed source and overall states;
  the prototype models only pending, enriching, and done. The RFP and constitution have priority, so
  backend contracts include failure states even if the prototype does not display them.
- **CF-005 — Predicted contact email**: The RFP requires a predicted email in contact detail, the
  prototype synthesizes one locally, and the CSV people data includes emails only inconsistently.
  The backend must return the value when available and label it predicted; no unsupported prediction
  algorithm is specified here.
- **CF-006 — Company update/delete**: The RFP's weekly schedule mentions company CRUD, but its mandatory
  feature table defines list and add only, and manual field editing is explicitly non-mandatory. The
  The approved 2026-08-12 decision adds confirmed single/bulk company deletion while company editing
  remains outside the MVP.
- **CF-007 — Prototype-only behavior**: The prototype shows a generated outreach suggestion, uses
  local-only prompt persistence, guesses decision role from titles, and accepts arbitrary login data.
  These simulations are not backend business rules. Only RFP-supported contact fields, real
  authentication, and persistent prompt behavior are specified.
- **CF-008 — LLM Recovery provenance enum**: Recovery writes use the dedicated
  `provenance_origin` value `LLM_RECOVERY`. The database enum must include it before recovery can
  persist changes. Recovery remains best effort and its failure does not fail opportunity analysis.

### Dependencies

- Accessible public company websites, including relevant about and careers content.
- Authorized LinkedIn access through the supplied account/cookie or a supplied third-party service.
- Credentials for a live opportunity-analysis provider or an approved mock, as allowed by the RFP.
- A future frontend may consume the documented backend contract, but frontend delivery is neither a
  dependency nor part of this feature.
- A host capable of running the documented Docker Compose workflow.

### Out of Scope

- Multiple roles, permissions administration, team management, and billing.
- OAuth or other social sign-in.
- Large-scale rotating proxies or LinkedIn account farms; the RFP expects one account or API key.
- A mobile application and an Additional Information UI for generic CSV fields.
- Manual editing of AI assessment or synthesized-context fields; those values remain prompt-generated.
- Apollo synchronization and Apollo account-management behavior. CSV-defined Apollo fields remain
  imported generic storage/response data but do not require live Apollo integration.
- Prototype-only outreach-generation behavior not required by the RFP.
- Any source, scoring rule, merge behavior, or workflow not supported by the sources or approved
  decisions. In particular, the application does not define hidden scoring weights or fixed AI
  conclusions outside the captured opportunity prompt.

### Resolved Business Decisions

1. **Q1 — Shared ownership and reject/skip duplicate policy**: Company records and the prompt are
   shared. Duplicate matching uses website, then LinkedIn, then name. Manual duplicates are rejected;
   imported duplicates are skipped and reported; duplicates are never merged.
2. **Q2 — Canonical and additional field boundary**: Explicit RFP Section 3 groups are canonical
   typed fields. Other known and unknown CSV columns round-trip through generic additional fields;
   frontend rendering and live Apollo synchronization remain out of scope.
3. **Q3 — Available-source partial-success policy**: Manual records auto-start, imported records
   remain pending, website and LinkedIn are attempted when supplied, careers/news are best effort,
   name-only runs fail, and partial source success plus valid opportunity analysis yields DONE.
4. **Q4 — Immutable retries**: Failed-source retry creates a child job and reuses successful parent
   snapshots; manual AI-only retry creates an analysis attempt without source refetch. Previous valid
   projections remain active until valid replacement output is promoted.
5. **Q5 — Opportunity and budget semantics**: Empty `opportunityTypes` is a valid no-opportunity
   result; non-empty values use the four approved unique enums. Imported and structured AI budget
   may be UNKNOWN; for AI this means insufficient evidence and is not a validation failure.
6. **Q6 — Backend-only additional CSV fields**: Known and unknown additional headers, including
   corrected `apolloLists`, are preserved and returned generically without frontend requirements.
7. **Q7 — Prompt-driven AI semantics**: The captured prompt and collected evidence determine all
   AI assessment/context content. The application enforces only the structured contract, preserves
   provider output without substituting fixed conclusions, and bounds synthesized summaries to keep
   them concise.
8. **Q8 — LinkedIn actor-shape mapping**: Variant actor fields are normalized into supported
   canonical fields when applicable and otherwise retained as flat `additionalFields`; preferred
   sources still win and fallback occurs only when the preferred value is absent.
9. **Q9 — Best-effort LLM Recovery**: Recovery may fill or evidence-correct canonical values using
   completed sanitized source snapshots, records `LLM_RECOVERY` provenance, and never prevents
   opportunity analysis when the recovery call fails.

Q1–Q6 were approved by the user on 2026-08-10. Q7, Q8, and the evidence-grounded AI UNKNOWN budget
clarification were approved on 2026-08-12. Q9 was merged from the approved 2026-08-13 recovery work.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: An authenticated user can complete 100% of the approved add-or-import, observe,
  enrich, and review journeys through the documented backend contract.
- **SC-002**: Every acceptance criterion has at least one automated test, and 100% of those tests pass
  before the related requirement is accepted.
- **SC-003**: For every tested multi-source run in which at least one source succeeds and another
  fails, 100% of fields saved by successful sources remain available after the failure.
- **SC-004**: 100% of tested malformed or schema-invalid opportunity-analysis outputs are rejected
  before persistence as valid opportunity data.
- **SC-005**: Every rejected CSV row in the acceptance dataset is reported with its row location and
  reason, and zero rejected rows create a company record.
- **SC-006**: Every tested invalid API input produces its documented error response, and zero invalid
  inputs proceed into business processing.
- **SC-007**: Company detail exposes 100% of canonical fields and round-trips 100% of tested known,
  unknown, and empty additional CSV fields without loss, including normalized `apolloLists`.
- **SC-008**: The complete approved MVP starts through Docker Compose and completes the documented
  end-to-end backend demo on a host without service dependencies installed directly.
- **SC-009**: Repository scanning and captured runtime/build/test logs find zero committed or logged
  secrets, credentials, cookies, tokens, or API keys.
- **SC-010**: The approved MVP is demonstrable within the RFP's five-working-day window by two
  developers, with any excluded work explicitly documented rather than silently substituted.

## Assumptions

- The product is intended as an internal HiLab sales tool with one shared workspace for company
  records and the saved prompt. Registration nevertheless accepts any valid email domain without an
  invitation or prior approval. Multi-role and team-management behavior is excluded by the RFP.
- Email/password authentication and a basic session are sufficient; password-policy details beyond
  input validation are not supplied by the source documents.
- Company name is the only explicitly required manual-entry value. Website and LinkedIn are optional;
  a name-only record is created, but its automatic enrichment run ends FAILED because it has no
  source address.
- The reference CSV describes expected shapes and representative values, not current factual truth
  about the sample companies and not a mandate to integrate with every system named in its columns.
- Enriched fields can be missing, estimated, or unverified; the API preserves absence explicitly
  rather than silently replacing it with fabricated values.
- Website crawler fallback to a headless browser is permitted when the page looks client-rendered or
  too sparse for meaningful extraction.
- External credentials and any required permission to access LinkedIn or other sources will be
  supplied and managed outside version control and logs.
- A live LLM provider and an approved mock are both acceptable for the MVP because the RFP explicitly
  permits either, provided output validation behavior is identical.
- Gemini model names are treated as provider-managed runtime configuration and may change when older
  models are deprecated.
- Prompt changes apply to INITIAL and SOURCE_RETRY jobs created afterward. Manual AI-only retry reuses
  the relevant job's immutable prompt snapshot and never silently re-analyzes with a newer prompt.
- Data-retention periods, import size limits, and quantitative response-time targets are not defined
  by the sources and therefore are not introduced as MVP requirements.
