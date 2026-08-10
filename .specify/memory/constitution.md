<!--
Sync Impact Report
- Version change: 1.0.0 -> 1.0.1
- Modified principles:
  - VIII. Compose-Complete, Time-Boxed MVP (clarified one workweek as five working days)
- Added principles: none
- Added sections: none
- Removed sections: none
- Follow-up TODOs: none
-->
# Company Enrichment Backend Constitution

## Core Principles

### I. Specification Fidelity
The approved specification is the sole source of truth for business behavior, scope, and acceptance
criteria. The team MUST NOT infer or invent missing business rules. Ambiguities, omissions, and
conflicts MUST be recorded and resolved through specification clarification before affected work is
implemented. The constitution governs delivery constraints; the approved specification governs what
the product does.

Rationale: explicit decisions prevent plausible assumptions from becoming accidental product policy.

### II. Acceptance Criteria Are Test Obligations
Every acceptance criterion in the approved specification MUST map to one or more automated tests.
Tests MUST cover the observable success or failure described by the criterion and MUST pass before
the criterion is considered complete. A criterion without a corresponding test is incomplete.

Rationale: acceptance criteria remain enforceable only when they are executable and repeatable.

### III. Explicit API Contracts
Every API boundary MUST validate inputs before invoking business logic. API documentation MUST define
the accepted input, successful response, status codes, and error response shape for each operation.
Invalid or unsupported input MUST produce a deliberate, documented error response rather than an
uncaught failure or silent coercion.

Rationale: a stable, explicit contract lets clients integrate safely and makes failures diagnosable.

### IV. Adapter-Based, Asynchronous Enrichment
Every external data source MUST be accessed through an adapter interface that isolates provider
authentication, rate limits, retries, response mapping, and provider-specific errors from enrichment
orchestration. Enrichment MUST execute asynchronously outside request-response processing. APIs MUST
return control without waiting for source collection or AI analysis to finish, and job or source
status MUST be queryable.

Rationale: adapters preserve replaceability while asynchronous execution keeps slow and unreliable
sources from blocking API clients.

### V. Partial Success Is Durable
Failure of one enrichment source MUST NOT discard, roll back, or overwrite successful data from other
sources. Source-level outcomes and errors MUST be recorded independently, successful results MUST be
saved durably, and retry behavior MUST target failed work without requiring successful work to be
lost or repeated unnecessarily.

Rationale: enrichment is inherently failure-prone, so partial results are valuable product data.

### VI. Validated Structured AI Output
LLM integrations MUST request structured JSON with an explicit schema. Every response MUST be parsed
and validated against that schema before persistence or downstream use. Malformed, incomplete, or
out-of-contract output MUST be treated as a source failure and MUST NOT be saved as valid enriched
data.

Rationale: probabilistic output becomes safe application data only at a strict validation boundary.

### VII. Secrets Stay Secret
Secrets, credentials, session cookies, tokens, and API keys MUST NOT be committed to version control
or written to application, worker, test, or build logs. Runtime secrets MUST enter through ignored
environment files or an external secret mechanism. Example configuration MUST contain placeholders
only, and logs MUST redact sensitive values and sensitive request metadata.

Rationale: external-source access and AI integrations create high-impact credentials that require a
hard separation from code and observability data.

### VIII. Compose-Complete, Time-Boxed MVP
The complete MVP MUST start and run through Docker Compose, including every service required for its
documented end-to-end backend workflow. The default implementation plan MUST fit two developers
working for five working days (one workweek). Scope and design choices MUST favor the smallest reliable implementation that
satisfies the approved specification; additions beyond it require an explicit specification change
and must not jeopardize the approved MVP.

Rationale: operability and a fixed delivery capacity are product constraints, not post-MVP cleanup.

## Engineering Constraints

- Provider-specific models and errors MUST be translated at adapter boundaries; core services MUST
  depend on internal contracts rather than provider SDK types.
- Asynchronous jobs MUST expose explicit lifecycle states and enough source-level diagnostics to
  distinguish pending, active, successful, and failed work without exposing secrets.
- Persistence boundaries MUST protect already successful source results when later work fails.
- LLM schemas and API contracts MUST be version-controlled alongside the code that consumes them.
- Docker Compose configuration and example environment configuration MUST be sufficient for a new
  developer to run the MVP using documented commands without installing service dependencies on the
  host.

## Delivery and Review Gates

Before implementation, reviewers MUST confirm that planned behavior traces to an approved
specification statement and that no unresolved business rule is being assumed. Before merge, each
change MUST demonstrate:

1. Traceability from affected acceptance criteria to passing automated tests.
2. Input validation and documented success and error contracts for affected APIs.
3. Adapter isolation, asynchronous execution, and partial-success preservation where enrichment is
   affected.
4. Schema validation before any affected LLM output is saved or consumed.
5. No committed or logged secrets, credentials, cookies, tokens, or API keys.
6. A successful Docker Compose verification for changes that affect runtime integration.
7. Continued feasibility within the two-developer, five-working-day MVP or an approved scope amendment.

Reviews MUST reject changes that fail any applicable gate. Deferred or unclear behavior MUST return
to specification clarification rather than being resolved only in code or review discussion.

## Governance

This constitution is binding for planning, implementation, testing, and review of the Company
Enrichment backend. Business behavior remains subordinate to the approved specification; when a
specification request conflicts with this constitution, implementation MUST pause until the conflict
is resolved by an approved amendment to the appropriate artifact.

Amendments require a documented proposal, rationale, impact assessment, and explicit project-owner
approval. Each amendment MUST update the Sync Impact Report and the Last Amended date. Versioning
follows semantic versioning: MAJOR for incompatible governance changes or principle removals, MINOR
for new principles or materially expanded obligations, and PATCH for non-semantic clarifications.

Every plan and pull request MUST include a constitution compliance review. Any exception MUST be
documented with scope, owner, expiry condition, and project-owner approval; undocumented exceptions
are prohibited.

**Version**: 1.0.1 | **Ratified**: 2026-08-10 | **Last Amended**: 2026-08-10
