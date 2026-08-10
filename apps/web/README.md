# HiLab Prospector Frontend

React + TypeScript frontend implemented from the supplied Company Enrichment prototype.

## Run with Docker Compose

From the repository root:

```powershell
docker compose up -d --build
```

Open `http://localhost:3000`. Nginx serves the SPA and proxies `/api` and `/health` to the backend container.

To use PostgreSQL already running on the Windows host, create a gitignored root `.env` from `.env.example` and set `DATABASE_URL` with `host.docker.internal` as the hostname. Do not commit this file.

## Local frontend development

```powershell
cd apps/web
npm install
npm run dev
```

Vite runs on `http://localhost:5173` and proxies API calls to `http://localhost:8000`.

## Implemented flows

- Register, login, restore session, and logout.
- Company list with search, status filter, pagination, and empty/error/loading states.
- Manual company creation with duplicate and validation feedback.
- Company and contact detail views.
- CSV drag/drop, preview, valid/invalid/duplicate reporting, confirm, and cancel.

Prompt settings and manual enrichment actions are not rendered because the current backend does not expose those APIs.
