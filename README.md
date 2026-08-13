sss# HiLab Prospector — Company Enrichment MVP

Backend services and a React demo for collecting company information and generating a grounded
Gemini opportunity assessment.

## Services

| Service | Source | Dockerfile | Responsibility |
|---|---|---|---|
| Frontend | `apps/web` | `apps/web/Dockerfile` | React SPA served by Nginx |
| API | `apps/api` | `apps/api/Dockerfile` | FastAPI, auth, CRUD, CSV, settings, job APIs, Swagger |
| Worker | `apps/api` | `apps/api/Dockerfile.worker` | Crawlers, normalization, PostgreSQL job queue, Gemini |
| Database | `infra/postgres` | `infra/postgres/Dockerfile` | PostgreSQL 16 durable storage |

The API and worker are separate runtime services but share one Python codebase to keep domain models
and adapter contracts consistent. See [service architecture](docs/architecture/services.md).

## Run everything with one command

Requirements: Docker Desktop with Docker Compose.

```powershell
Copy-Item .env.example .env
# Fill only the provider credentials needed for the demo, then run:
docker compose up --build
```

Use `docker compose up -d --build` to run in the background.

- Web app: http://localhost:3000
- Swagger UI: http://localhost:8000/docs
- OpenAPI JSON: http://localhost:8000/openapi.json
- Readiness: http://localhost:8000/health/ready

Migrations run automatically when the API starts. The worker waits for both PostgreSQL and the API
to be healthy. Stop the stack with `docker compose down`; database data remains in the named volume.

## Environment configuration

`.env.example` is the committed template. Copy it to the gitignored `.env`; never commit or paste
real passwords, session cookies, Apify tokens or Gemini API keys into source or logs.

### LinkedIn through Apify

1. Create an Apify token in the Apify Console.
2. Set `LINKEDIN_ENABLED=true` and `APIFY_API_TOKEN`.
3. Verify `APIFY_ACTOR_ID`, `APIFY_POSTS_ACTOR_ID` and `APIFY_EMPLOYEES_ACTOR_ID` are available to the
   account before the demo.
4. Keep the shared throttle defaults unless the provider allows otherwise:
   `LINKEDIN_MAX_CONCURRENCY=1`, `LINKEDIN_MIN_INTERVAL_SECONDS=5`,
   `LINKEDIN_MAX_RETRIES=3`.

Missing or rejected LinkedIn configuration marks only the LinkedIn source attempt `FAILED`; other
sources and their data remain intact. Throttling reduces request pressure but cannot guarantee that
LinkedIn or an Apify actor will never block or rate-limit access.

### Gemini opportunity analysis

Set `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, and `GEMINI_MODEL`. The worker sends the active prompt
snapshot plus sanitized source evidence and requests structured JSON. Output is validated before it
is promoted. Edit or reset the business prompt from **Cài đặt**; the new active version applies only
to jobs created afterward.

## Demo workflow

1. Register or sign in.
2. Add a company manually (enrichment is queued automatically) or import CSV rows.
3. Open Company Detail to watch source and AI progress.
4. Correct company fields or crawl target URLs with the pencil controls.
5. Use **Retry enrich** to crawl the latest targets, or **Chạy lại AI** to reassess the latest stored
   factual data without refetching sources.

## API integration

FastAPI generates Swagger and OpenAPI from the running application. The approved handoff contract is
also versioned at `specs/001-company-enrichment-mvp/contracts/openapi.yaml`. Authentication uses an
HttpOnly session cookie, so UI/Postman clients must retain cookies between requests.

Common endpoints:

- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`
- `GET|POST|PATCH /api/v1/companies`
- `GET /api/v1/companies/{companyId}`
- `POST /api/v1/companies/{companyId}/enrichment`
- `POST /api/v1/companies/{companyId}/ai-retries`
- `POST /api/v1/imports/preview`
- `GET|PUT /api/v1/settings/opportunity-prompt`

## Verification

```powershell
cd apps/api
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check --no-cache app tests

cd ..\web
npm.cmd test -- --run
npm.cmd run lint
npm.cmd run build
```
