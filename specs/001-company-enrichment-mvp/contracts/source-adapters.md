# External Source Adapter Contracts

## Common source boundary

Application orchestration depends on `collect(SourceRequest) -> SourceResult`, never on provider SDK or browser types. Adapters do not write company records. Orchestration stores the sanitized result/evidence as an immutable raw adapter snapshot and also stores its normalized snapshot; credentials and full raw HTML are excluded.

`SourceRequest` carries job/source-attempt correlation, company identity, the one validated public target relevant to the adapter, and a deadline. URLs pass SSRF validation before collection. `SourceResult` carries source type, adapter result `SUCCEEDED | FAILED | SKIPPED`, normalized candidate fields, safe evidence, sanitized failure code/reason, and observation time.

Persisted mapping is explicit:

| Adapter/provider term | Persisted/API source state |
|---|---|
| request not started | `WAITING` |
| outbound work active | `CRAWLING` |
| `SUCCEEDED`, useful or no-change result | `COMPLETED` |
| `FAILED` | `FAILED` |
| `SKIPPED` | `SKIPPED` |

`DONE` is reserved for an overall enrichment job and is never a source-success synonym. Provider or legacy `DONE` source values are translated to `COMPLETED` at this boundary.

## Source-specific rules

### Website

- Accept only public `http`/`https` targets after DNS, address, and redirect checks.
- Use bounded HTTP extraction first and browser fallback only when required.
- Reject loopback, link-local, private-network, credential-bearing, and disallowed redirects.

### LinkedIn

- Accept only a normalized LinkedIn company URL and authorized runtime-injected access.
- Never expose cookies or credentials through results, screenshots, exceptions, traces, or logs.
- Coordinate across every worker through the PostgreSQL-backed throttle, configured by:

```env
LINKEDIN_MAX_CONCURRENCY=1
LINKEDIN_MIN_INTERVAL_SECONDS=5
LINKEDIN_MAX_RETRIES=3
```

- Acquire a shared lease before each outbound request; enforce both maximum concurrency and the minimum interval between request starts globally, not per worker.
- On HTTP 429, honor a valid `Retry-After`; otherwise use bounded backoff. Never exceed `LINKEDIN_MAX_RETRIES` automatic retries.
- Exhaustion marks only the LinkedIn source attempt `FAILED`. Other completed attempts/snapshots are unchanged.
- Throttling reduces provider pressure; it does not guarantee LinkedIn will never block access.
- Apollo is not an adapter. Apollo fields remain imported data only.

### Careers and News

Careers uses a validated URL discovered from a permitted company website and returns hiring signals. News uses validated public queries/URLs and returns business-signal evidence. Both are best effort; their failure cannot erase other results.

## Failure taxonomy

| Code | Retryable | Meaning |
|---|---:|---|
| `SOURCE_TIMEOUT` | yes | bounded deadline expired |
| `SOURCE_RATE_LIMITED` | yes | provider requested backoff; valid Retry-After honored |
| `SOURCE_UNAVAILABLE` | yes | transient network/5xx failure |
| `SOURCE_AUTH_REQUIRED` | no | credential absent, expired, or rejected |
| `SOURCE_BLOCKED` | no | provider denied/blocked access |
| `SOURCE_INVALID_INPUT` | no | missing/unsupported identifier |
| `SOURCE_UNSAFE_TARGET` | no | SSRF/redirect rejection |
| `SOURCE_PARSE_FAILED` | no | response could not be normalized |
| `SOURCE_NO_DATA` | no | reachable but no useful new data |

## Immutable retry inputs

- Automatic transport retries are bounded within the same immutable source-attempt record's execution metadata.
- User failed-source retry selects only source types whose original attempts are `FAILED`, creates a child job, and creates new source attempts for those types.
- Parent job state and original attempts/snapshots are never reopened or modified.
- Parent `COMPLETED` snapshots are referenced as `REUSED`; selected successful retry snapshots are `RETRIED`.
- AI reruns only when at least one selected retry produces useful changed data. It consumes unchanged reused snapshots plus the new retry snapshot.
- No useful data leaves the active assessment/canonical projection unchanged and may complete the
  child `DONE/NO_CHANGE` only when a valid baseline assessment remains active; without a valid
  baseline it is `FAILED`. Retry failure also leaves the projection unchanged.

## Field precedence and provenance

The merge service applies approved precedence: explicit manual input wins; later enrichment may replace earlier enrichment; first import fills empty fields; later CSV imports do not overwrite non-empty canonical values; derived count fields are not recalculated unless specified. Each accepted value records origin and source/analysis/import reference. Losing candidates remain raw evidence and do not replace the winner.

## AI adapter

`analyze(AnalysisRequest) -> raw JSON value` receives only the immutable prompt snapshot and successful
source snapshots selected for the attempt. Each input has a stable `source-attempt:{id}` evidence
reference, source type/reliability, URL, observation time, deterministic normalized data, and the
sanitized supporting evidence already stored for that source attempt. It excludes cookies, keys,
tokens, passwords, authorization headers, failed-attempt payloads, full raw HTML, and provider secrets.

The application validates output against `opportunity-analysis.schema.json` before persistence.
`opportunityTypes: []` and AI `budgetSignal: UNKNOWN` are valid and do not retry. Invalid structure,
unsupported or duplicate opportunity values, malformed JSON, unknown evidence references, and other
schema violations trigger bounded automatic retry. Exhaustion records a failed AI attempt and never
overwrites an older valid assessment.

A manual AI-only retry creates a new auditable analysis attempt against the same successful snapshots and does not call any source adapter. A new assessment is created/promoted only after validation.

## Test doubles and controlled live tests

Deterministic fake adapters cover success, no useful data, timeout, rate limit, retry exhaustion, terminal failure, conflicts, and malformed AI output. Default automated tests make no live calls. Real Website/LinkedIn/AI adapter tests are opt-in controlled integrations using valid Day-1 configuration; no broad live-provider matrix is required for the five-day MVP.
