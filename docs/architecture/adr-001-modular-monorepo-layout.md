# ADR-001: Organize application code as a modular monorepo

## Status

Accepted

## Context

HiLab Prospector is an MVP built by a small team. It currently has two application codebases: a Python backend that runs as API and worker processes, and a React web application. PostgreSQL is the only durable store. Spec Kit artifacts and the supplied RFP/prototype/CSV inputs must remain easy to locate and must not be coupled to build contexts.

The previous root-level `backend/` and `frontend/` directories worked, but did not clearly separate deployable application code from product specifications and source inputs.

## Options considered

| Option | Advantages | Costs |
|---|---|---|
| Keep root `backend/` and `frontend/` | No path migration | Root mixes deployable code with product inputs and specifications |
| Use `apps/api` and `apps/web` | Clear deployment boundaries; familiar monorepo navigation; leaves room for future apps | Requires build/documentation path updates |
| Split into services/packages with Clean Architecture layers | Maximum theoretical isolation | Premature abstractions and substantially more navigation for a two-developer MVP |

## Decision

Place deployable code under `apps/`:

- `apps/api`: FastAPI application, worker entry point, migrations, and backend tests.
- `apps/web`: React SPA, frontend tests, and Nginx packaging.

Keep the API and worker in the same Python codebase. Keep Spec Kit artifacts in `specs/` and `.specify/`, and keep supplied business inputs under `docs/product-inputs/company-enrichment/`. Do not introduce `packages/`, microservices, or additional architecture layers without demonstrated reuse or independent scaling needs.

## Trade-offs

- Existing commands and artifact paths must use `apps/api` and `apps/web`.
- The name `api` contains worker code as well; this is accepted because both processes share domain modules, dependencies, migrations, and release cadence.
- A shared package may become useful later, but adding one now would create ownership and versioning overhead without reusable code.

## Consequences

- Docker build contexts match deployable units.
- The repository root clearly separates application code, specifications, architecture documentation, and supplied business inputs.
- Backend domain modules remain a modular monolith and can be extracted only when scaling or ownership constraints justify it.

## Revisit triggers

- API and worker require different release cadences or dependency sets.
- A third application needs substantial shared runtime code.
- Independent scaling or team ownership creates a proven service boundary.
