# StaffPilot

AI fulfillment engine for staffing agencies: from a job order to a submitted, interviewed and
started candidate with as little manual work as possible. The build plan is in
[docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md); how the code fits together is in
[docs/architecture.md](docs/architecture.md).

## Quick start (Docker)

Needs Docker Desktop (Compose v2) and GNU make.

```bash
cp .env.example .env
make dev     # builds and starts db, redis, api, worker and web
make seed    # demo accounts, password: staffpilot-demo
```

Open http://localhost:3000 and sign in as `owner@demo.staffpilot.dev`.

| Service  | Address                          |
|----------|----------------------------------|
| Web app  | http://localhost:3000            |
| API docs | http://localhost:8000/api/docs   |
| Postgres | localhost:5432                   |
| Redis    | localhost:6379                   |

## Commands

| Command                   | What it does                                              |
|---------------------------|-----------------------------------------------------------|
| `make dev`                | Build and start every service                             |
| `make test`               | Backend tests, then frontend typecheck and lint           |
| `make e2e`                | Playwright browser tests against the running stack        |
| `make migrate`            | Apply database migrations                                 |
| `make migration m="..."`  | Generate a migration from model changes                   |
| `make seed`               | Load demo data                                            |
| `make logs` / `make down` | Follow logs / stop everything                             |

Backend tests create and migrate a throwaway `staffpilot_test` database; dev data is untouched.

## Running without Docker

You need Postgres 16 (with pgvector for C1+), Python 3.12 via [uv](https://docs.astral.sh/uv/),
and Node 24.

1. Create the restricted app role the API connects as. Run
   `config/postgres/init/01-app-role.sh`, or the equivalent SQL:
   `CREATE ROLE staffpilot_app LOGIN PASSWORD 'staffpilot_app' NOSUPERUSER NOBYPASSRLS;`
2. Point `DATABASE_URL` / `DATABASE_ADMIN_URL` in `.env` at your server. Without Redis,
   set `CELERY_TASK_ALWAYS_EAGER=true` so tasks run inline.
3. API: `cd apps/api && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload`
4. Web: `cd apps/web && npm install && npm run dev`
5. Tests: `cd apps/api && uv run pytest` and `cd apps/web && npm run check`

## Layout

```
apps/api/        FastAPI backend: core/ (config, db, tenancy, security), ai/, events/, modules/
apps/web/        Next.js app (App Router)
config/postgres/ database init scripts
docs/            plan, architecture, data model, decisions (ADRs)
scripts/         seed and import scripts
```
