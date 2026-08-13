# Quickstart: Company Enrichment MVP

This is the current run/verification contract for the API, worker, and existing web client in the monorepo.

## 1. Prerequisites

- Docker Engine with Compose v2
- Git
- Day-1 authorized LinkedIn access/configuration for controlled real-adapter verification
- AI provider credentials or approved mock mode

LinkedIn access is an external prerequisite and delivery risk. Default automated tests use fakes and do not require live credentials.

## 2. Configure

Copy `.env.example` to an ignored local `.env`. Use placeholders in committed files and inject real secrets only at runtime.

```env
APP_ENV=local
DATABASE_URL=postgresql+asyncpg://app:app@db:5432/company_enrichment
SESSION_COOKIE_SECURE=false
AI_PROVIDER=mock
LINKEDIN_ENABLED=false
LINKEDIN_MAX_CONCURRENCY=1
LINKEDIN_MIN_INTERVAL_SECONDS=5
LINKEDIN_MAX_RETRIES=3
```

Provider keys/cookies are intentionally omitted. Never commit or log them.

## 3. Start the complete MVP

```powershell
docker compose up --build -d
docker compose ps
curl.exe -i http://localhost:8000/health/ready
```

Expected ready response: HTTP 200 with `{"status":"ready"}`. If PostgreSQL/queue coordination is unavailable, readiness returns the common problem body with HTTP 503.
The web client runs from the same Compose stack and consumes the backend contract for list, detail, contact, import, create, and prompt settings flows.

## 4. Automated verification

```powershell
docker compose run --rm api pytest -q tests/unit tests/contract tests/integration tests/acceptance
docker compose config
```

The default suite uses fake Website, LinkedIn, Careers, News, and AI adapters. Real adapter tests are explicit controlled opt-in tests only.

## 5. Acceptance Walkthroughs

### Request-time versus background errors

- unreadable/unsupported CSV or multipart container syntax → 400;
- invalid JSON body structure, fields, or parameters → 422;
- missing session → 401; insufficient permission if introduced → 403;
- missing ID → 404; duplicate/invalid state → 409;
- unexpected synchronous API failure → 500;
- required dependency unavailable before request acceptance → 503.

Every body uses `application/problem+json` with `type`, `title`, `status`, `code`, `detail`, and `requestId`. After a job returns 202/201, source or AI failure is read from `/api/v1/enrichment-jobs/{jobId}`; the original request does not later become an HTTP error.

### Manual creation and initial enrichment

1. Authenticate.
2. POST `/api/v1/companies` with name plus Website and/or LinkedIn.
3. Observe an INITIAL job returned before work finishes.
4. Poll `/api/v1/enrichment-jobs/{jobId}`.

Expected: prompt version/content was captured at job creation. Source attempts use `COMPLETED` on success. Overall becomes `DONE` only with at least one COMPLETED source and valid AI output; optional sources may remain FAILED. A name-only record becomes FAILED with clear safe reason.

### Empty and invalid opportunity types

Fake AI scenarios must demonstrate:

1. `opportunityTypes: []` passes, creates an assessment, and causes no retry.
2. A unique subset of `STAFF_AUG`, `AI_PLATFORM`, `PROJECT_BASED`, `SOLUTION_PARTNER` passes.
3. Duplicate, `NO_FIT`, or any unsupported value fails schema validation and triggers bounded automatic retry.
4. AI `budgetSignal: UNKNOWN` passes with AI origin and UNKNOWN evidence; imported `UNKNOWN` is
   returned with `budgetSignalOrigin: IMPORTED`.
5. A populated AI field cites only `source-attempt:{id}` values supplied to that attempt; invented
   references fail validation and retry. In Company Detail, activate “Kiểm chứng” to inspect status,
   confidence, reason, and the corresponding source link.

### Manual AI-only retry

1. Run a fake scenario where a source completes but AI exhausts automatic retries.
2. POST `/api/v1/enrichment-jobs/{jobId}/ai-retries`.
3. Inspect the new analysis attempt and adapter call counters.

Expected: successful source snapshots are reused; source adapter call counts do not increase; failed attempts remain visible. Valid new output promotes an assessment. Failed manual retry retains any previous valid assessment and canonical values.

### Retry failed optional source from DONE

1. Create a job with Website/LinkedIn COMPLETED, News FAILED, valid AI, overall DONE.
2. POST `/api/v1/enrichment-jobs/{jobId}/source-retries` with `{"sources":["NEWS"],"reason":"manual retry"}`.
3. Poll the returned child job.

Expected: parent remains DONE; Website/LinkedIn appear as REUSED and are not refetched; only News receives a new attempt. Useful new News data triggers AI using reused plus new snapshots and promotes only valid output. No useful data returns child `DONE/NO_CHANGE` because the valid baseline remains active; failure returns child FAILED. In both cases old canonical data/assessment remain unchanged. A child without a valid baseline cannot use `NO_CHANGE` to become DONE.

### CSV preview and additional fields

1. Preview a CSV containing valid, invalid, duplicate, known extra, `apolloLists;`, and an unknown `futureColumn`.
2. Confirm the preview.
3. Fetch created Company Detail.

Expected: only VALID rows create PENDING companies. Known/unknown values round-trip in `additionalFields`; `apolloLists;` returns only as `apolloLists`; a row with no extras returns `{}`. Generic rendering of `additionalFields` in the frontend is outside the MVP.

### Financial extraction and best-effort LLM Recovery

1. Run enrichment against fake completed Website and LinkedIn snapshots that contain a supported
   financial value plus one missing canonical field.
2. Inspect the company, field provenance, adapter counters, and subsequent AI-analysis attempt.
3. Repeat with recovery returning invalid JSON or raising a provider error.

Expected: the financial pass uses saved Website corpus text and writes only validated financial
fields with Website provenance. Recovery receives sanitized completed-source evidence and any
accepted change uses `LLM_RECOVERY` provenance. Neither pass refetches sources. A recovery failure
records a safe diagnostic and opportunity analysis still runs with the successfully collected data.

### Shared LinkedIn throttling

With fake clock/provider and at least two workers, verify the configured global maximum concurrency and minimum interval. Fake 429 returns a valid `Retry-After`; calls wait accordingly and stop after the configured retry limit. Exhaustion marks LinkedIn FAILED while other COMPLETED source data remains intact. This does not assert LinkedIn can never block access.

### Prompt history and reset

Start a job on prompt A, activate B, and confirm the running job retains A. Reset creates/activates a new version copied from the immutable default; it neither modifies the system default nor deletes A/B history.

## 6. Security and Release Gates

```powershell
docker compose logs api worker
git grep -n -I -E "(api[_-]?key|authorization:|cookie:|password=|token=)" -- . ":(exclude).env.example"
docker compose run --rm api pytest -q tests/acceptance
```

Review logs/results manually for zero secrets, raw cookies, authorization headers, prompts, or raw HTML. Complete Compose readiness, OpenAPI/JSON Schema validation, all AC tests, and the demo before release.

## 7. Stop

```powershell
docker compose down
```
