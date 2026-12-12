# StaffPilot

AI bench sales engine for staffing agencies. Our API pulls live C2C requirements, matches them to
the bench consultants they fit, and puts them in one place, so the bench sales team can contact the
vendor when there is a proper match. Recruitment (client job orders) is a secondary module, off by
default. The build plan is in
[docs/PROJECT_PLAN.md](docs/PROJECT_PLAN.md); how the code fits together is in
[docs/architecture.md](docs/architecture.md). Bench sourcing quality gates (BS8–BS11) are in
[PROJECT_PLAN.md](docs/PROJECT_PLAN.md) sections 5.1 and 5.2; the recruitment switch is in
[ADR 017](docs/decisions/017-recruitment-switch.md).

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

On Windows, use 127.0.0.1 in database URLs; localhost can add seconds per connection because IPv6 is tried first.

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

## Production

One Linux VM runs everything with `docker-compose.prod.yml`: the API, a worker, one beat
scheduler, the web app, a one-shot `migrate` service, and Caddy for HTTPS. Postgres and Redis
are managed services.

**Prerequisites:** Docker with the Compose plugin; a domain whose DNS points at the VM (ports
80 and 443 open); managed Postgres 16+ with pgvector and managed Redis; an S3 (or R2) bucket;
SendGrid (a verified sender, Inbound Parse for the inbound domain); a Twilio number; Anthropic
and Voyage AI keys.

**First deploy**

1. In the database, as the owner: `CREATE EXTENSION IF NOT EXISTS vector;` and create the app
   role: `CREATE ROLE staffpilot_app LOGIN PASSWORD '<random>' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;`
2. `cp config/production.env.template .env`, fill in every value (`chmod 600 .env`). The API
   refuses to start while a required production setting is missing or unsafe.
3. `docker compose -f docker-compose.prod.yml up -d --build`. `migrate` applies migrations
   with `DATABASE_ADMIN_URL` before the API starts; `docker compose -f docker-compose.prod.yml ps`
   shows health, and `https://<DOMAIN>/api/v1/health/ready` checks the database and Redis.
4. Create the first agency at `https://<DOMAIN>/signup` with `SIGNUP_CODE`; invite the team
   from Settings, Team. The dashboard's Setup status card lists anything still missing.
5. Point Twilio's incoming-message and status webhooks and SendGrid's Inbound Parse at the URLs
   in the template.

**Migrate:** runs on every `up`; to run it alone, `docker compose -f docker-compose.prod.yml run --rm migrate`.

**Backup:** `scripts/backup_db.sh` (pg_dump through a Postgres container, gzipped into
`./backups`; set `BACKUP_UPLOAD_URI` to copy it to S3). Run it daily from cron, e.g.
`0 3 * * * cd /srv/staffpilot && scripts/backup_db.sh`.

**Restore:** into an empty database with the extension and app role from step 1:
`gunzip -c backups/<file>.sql.gz | docker run --rm -i --network host postgres:17-alpine psql --set ON_ERROR_STOP=1 "<owner URL without +psycopg>"`,
then `up -d`.

**Upgrade:** take a backup, `git pull`, then `docker compose -f docker-compose.prod.yml up -d --build`
(migrations run first). Legal pages at `/privacy` and `/terms` are draft templates: have counsel
replace them before inviting agencies.

## Layout

```
apps/api/        FastAPI backend: core/ (config, db, tenancy, security), ai/, events/, modules/
apps/web/        Next.js app (App Router)
config/postgres/ database init scripts
docs/            plan, architecture, data model, decisions (ADRs)
scripts/         seed and import scripts
```
