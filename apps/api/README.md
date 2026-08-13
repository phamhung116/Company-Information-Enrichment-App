# Company Enrichment Backend

Location in the monorepo: `apps/api`.

Implemented foundation scope:

- FastAPI API and PostgreSQL 16 through Docker Compose
- Alembic greenfield schema for companies, imports, auth sessions, and future enrichment audit data
- email/password registration, login, logout, and opaque revocable cookie sessions
- shared-workspace company create/list/detail endpoints
- duplicate detection by website domain, LinkedIn company URL, then company name
- persisted CSV preview, confirm, cancel, duplicate reporting, and generic additional-field round trip

Authenticated users can edit factual company fields and effective Website, LinkedIn, Careers and
News crawl targets with MANUAL provenance. Retrying enrichment creates new immutable source attempts;
partial source failures remain visible and do not discard successful data. AI-only retry analyzes a
fresh snapshot of the latest factual data without feeding the previous AI assessment back as evidence.

## Run

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Readiness: `GET http://localhost:8000/health/ready`  
Interactive API: `http://localhost:8000/docs`

## Main API flow

1. `POST /api/v1/auth/register` with `{ "email": "user@example.com", "password": "password123" }`.
2. Keep the returned HttpOnly session cookie.
3. `POST /api/v1/companies` with a nonblank name and optional Website/LinkedIn URL.
4. `POST /api/v1/imports/preview` as multipart form data with a `file` field.
5. Inspect `GET /api/v1/imports/{importId}` and confirm with
   `POST /api/v1/imports/{importId}/confirm`.

Only confirmation creates CSV companies, and those companies remain `PENDING`. Local `.env` files,
credentials, tokens, cookies, and provider secrets must never be committed or logged.
