# HiLab Prospector

Company enrichment and opportunity discovery MVP, organized as a small modular monorepo.

## Repository structure

```text
apps/
|-- api/                  FastAPI API and PostgreSQL-backed worker
`-- web/                  React + TypeScript single-page application
docs/
|-- architecture/         Architecture decision records
`-- product-inputs/
    `-- company-enrichment/
                            RFP, prototype, reference CSV, and design inputs
specs/                    Spec Kit feature artifacts and API contracts
docker-compose.yml        Local application stack
```

The API and worker deliberately share one Python codebase and database. The web app is a separate deployment unit, served through Nginx. No shared package layer is introduced until real cross-application code reuse appears.

## Run

```powershell
Copy-Item .env.example .env
docker compose up -d --build
```

- Web application: `http://localhost:3000`
- API documentation: `http://localhost:8000/docs`
- Readiness: `http://localhost:8000/health/ready`

Local `.env` files and credentials must never be committed.

## Development

Backend commands run from `apps/api`; frontend commands run from `apps/web`. See each app's README for details.
