# Service architecture

The MVP runs as four Docker Compose services with one shared network:

```text
Browser
  |
  v
frontend (Nginx + React, port 3000)
  |
  v
api (FastAPI, port 8000) <------> db (PostgreSQL 16, port 5432)
                                      ^
                                      |
worker (PostgreSQL-backed queue, source adapters, Gemini analysis)
```

## Responsibilities

- `frontend`: serves the SPA and proxies `/api` and `/health` to FastAPI.
- `api`: authentication, company CRUD, CSV import, prompt settings, enrichment job creation,
  Company Detail projections, and OpenAPI/Swagger.
- `worker`: atomically claims jobs through PostgreSQL, runs source adapters independently, retains
  partial successes, normalizes and merges data, then runs structured Gemini opportunity analysis.
- `db`: durable business records, sessions, prompt versions, source/AI attempts, provenance, and the
  job queue. PostgreSQL is coordinated through row locking; Redis is not required for this MVP.

API and worker deliberately share the Python application package so contracts, models, adapters and
business rules do not drift. They are separate runtime services and have separate Dockerfiles and
commands. The database image has its own minimal Dockerfile based on the official PostgreSQL image.

## Data and failure boundaries

- Each external source has its own immutable attempt and terminal status.
- One failed source does not delete or roll back successful source snapshots or merged fields.
- Retrying enrichment creates a new job and new source attempts; previous history remains available.
- AI-only retry snapshots the latest factual company/contact/signal data, excludes the prior AI
  assessment as evidence, and gives explicit manual edits precedence over conflicting older values.
- A new assessment replaces the active assessment only after structured JSON validation succeeds.
