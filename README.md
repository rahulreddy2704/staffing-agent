# StaffPilot

AI fulfillment engine for staffing agencies: from a job order to a submitted, interviewed and
started candidate with as little manual work as possible. The build plan is in
[docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md); how the code fits together is in
[docs/architecture.md](docs/architecture.md).

## Quick start (Docker)

Needs Docker Desktop (Compose v2) and GNU make.

```bash
cp .env.example .env
make dev     # builds and starts db, redis, api, worker, beat and web
make seed    # demo accounts (password: staffpilot-demo); per agency 200 candidates (40 on the bench) and 10 jobs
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
They never call Claude or Voyage: both are faked.

## Settings for AI and files

Set these in `.env` (see `.env.example`):

| Variable | What it's for |
|---|---|
| `ANTHROPIC_API_KEY` | Resume parsing. Without it, uploads fail with a clear "AI parsing isn't set up" message |
| `VOYAGE_API_KEY`, `EMBEDDING_MODEL` | Candidate and job embeddings for matching (default `voyage-4`). Without a key, embedding is skipped and matching uses keyword search |
| `LLM_RERANK_MODEL` | Optional: a faster Claude model for ranking match candidates (10-second budget). Unset uses `LLM_MODEL`. Without `ANTHROPIC_API_KEY`, matches are ranked by rules |
| `STORAGE_BACKEND` | `local` (development, files under `STORAGE_LOCAL_DIR`) or `s3` (required in production) |
| `INBOUND_EMAIL_DOMAIN`, `INBOUND_WEBHOOK_SECRET`, `INBOUND_DAILY_LIMIT` | Job orders by email. Point the domain's MX record at SendGrid, and set the Inbound Parse URL to `https://<api>/api/v1/inbound/email/<secret>`. Without the secret, email intake is off |
| `S3_BUCKET`, `S3_REGION`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | For `s3`. The endpoint URL is for R2 or MinIO; without keys, boto3 uses its usual credential chain |
| `SECRETS_ENCRYPTION_KEY` | Encrypts the passwords and API keys agencies save with requirement sources (BS1). Development derives one from `SECRET_KEY`; production needs 32+ random characters. Changing it means re-entering those credentials |

To measure parsing with real Claude calls (C1: 50 resumes against a throwaway database; C2: 20 job orders, must-haves and speed, no database writes), and matching (C3: 10 jobs and 220 candidates; AI ranking and embeddings when the keys are set, rules otherwise):

```bash
cd apps/api && uv run python ../../scripts/eval_resume_parsing.py
cd apps/api && uv run python ../../scripts/eval_job_parsing.py
cd apps/api && uv run python ../../scripts/eval_matching.py
```

## Running without Docker

You need Postgres 16 (with pgvector for C1+), Python 3.12 via [uv](https://docs.astral.sh/uv/),
and Node 24.

1. Create the restricted app role the API connects as. Run
   `config/postgres/init/01-app-role.sh`, or the equivalent SQL:
   `CREATE ROLE staffpilot_app LOGIN PASSWORD 'staffpilot_app' NOSUPERUSER NOBYPASSRLS;`
2. Point `DATABASE_URL` / `DATABASE_ADMIN_URL` in `.env` at your server. Without Redis,
   set `CELERY_TASK_ALWAYS_EAGER=true` so tasks (resume parsing, imports) run inline during
   the request. Uploaded files go to `apps/api/var/storage` (gitignored).
3. API: `cd apps/api && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --timeout-keep-alive 75`
4. Worker and scheduler (requirement sources run on a schedule; skip with eager tasks):
   `cd apps/api && uv run celery -A app.workers.celery_app worker --loglevel=INFO` and, in
   another terminal, `uv run celery -A app.workers.celery_app beat --loglevel=INFO`
5. Web: `cd apps/web && npm install && npm run dev`
6. Tests: `cd apps/api && uv run pytest` and `cd apps/web && npm run check`
7. Demo data: `cd apps/api && uv run python ../../scripts/seed.py`

## Layout

```
apps/api/        FastAPI backend: core/ (config, db, tenancy, security), ai/, events/, modules/
apps/web/        Next.js app (App Router)
config/postgres/ database init scripts
docs/            plan, architecture, data model, decisions (ADRs)
scripts/         seed and import scripts
```
