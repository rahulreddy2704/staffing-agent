# CLAUDE.md — StaffPilot

## Project
AI fulfillment engine for US staffing agencies: job order → match → outreach →
pre-screen → submittal → schedule → follow-up → analytics. Full plan: docs/PROJECT_PLAN.md

## Stack
- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Celery + Redis, Postgres 16 + pgvector. Dependencies via uv (apps/api/pyproject.toml + uv.lock).
- Frontend: Next.js 16 App Router, TypeScript, Tailwind, shadcn/ui
- AI: all LLM calls go through apps/api/app/ai/llm.py. Prompts live in app/ai/prompts/.
- How it fits together: docs/architecture.md. Why: docs/decisions/.

## Rules
1. Multi-tenant: every table has agency_id; every query uses the tenancy dependency. Never skip it.
   - Models subclass `TenantScoped` (app/core/tenancy.py). Routers take `tenant: Tenant` (or `TenantAdmin`) and use `tenant.db`. Tasks open `tenant_session(agency_id)`.
   - A migration that creates a tenant table calls `enable_tenant_rls("<table>")` (migrations/rls.py). A test fails if one is missing.
   - References between tenant tables use `same_agency_fk()` (composite `(agency_id, x_id)`, since FK checks ignore RLS); the target table needs `UNIQUE (agency_id, id)`.
   - There is no cross-tenant session. A lookup that must find the tenant first (login email, token links, later inbound webhooks) is a SECURITY DEFINER function created with `create_lookup_function()` in a migration and called via `cross_tenant_lookup()`. Return only what's needed to find the tenant, then switch to `tenant_session()`.
   - Add rows with `session.add()`. ORM `insert()`, bulk update by primary key and changing `agency_id` are refused.
2. Every create/update/send action calls log_activity() in the same transaction. Tests fail any commit that writes tenant rows without one (ActivityGuard in tests/support.py).
3. Module layout: router.py (HTTP only), service.py (logic), models.py, schemas.py, tasks.py.
4. No business logic in routers. No direct vendor calls outside integrations/ or ai/.
5. Slow work (parsing, embeddings, sending, LLM calls in bulk) runs in Celery tasks. Enqueue with `run_after_commit()` so workers only see committed rows.
6. LLM outputs must be validated against Pydantic schemas (`LLMClient.structured()` with a `StructuredOutput` subclass). Never invent candidate experience.
7. Never use protected attributes (name, age, gender, race, photo) in matching or scoring.
8. Respect opt-outs (sms_opt_in, email_opt_out) in every outreach path.
9. Write tests for every service function. Run `make test` before saying a task is done.
10. Create an Alembic migration for every model change. Review autogenerate output: it renders Enum CHECK constraints twice.
11. Keep secrets in .env; update .env.example when adding a variable.
12. Declare a `relationship()` for foreign keys between rows inserted in the same transaction. SQLAlchemy orders INSERTs by relationships, not by bare foreign keys.
13. Endpoints require a session by default. A public endpoint must be added to `PUBLIC_ENDPOINTS` in tests/test_app.py.
14. Bench module: tailored resumes may reword, reorder and emphasize only. Never add skills,
    employers, dates, certifications or projects. Every change must trace to the base resume.
15. Nothing submits on a third-party site without a human click. The extension never auto-submits.
16. Each external source is an adapter in modules/sources/adapters/ behind SourceAdapter.
17. Visa and tax terms are hard filters in matching; never rank a blocked consultant.
18. Block duplicate submissions per consultant + end client across all vendors.

## Commands
- make dev      # start all services
- make test     # run backend + frontend tests
- make e2e      # Playwright against the running stack
- make migrate  # apply migrations
- make seed     # load demo data (password: staffpilot-demo)
- Without Docker: see "Running without Docker" in README.md

## Current focus
BS0–BS2 are built. BS3 (hotlists), BS4 (prepare & verify) and BS5 (apply, mailboxes, Chrome extension) are merged on main with migrations 0009–0011: their APIs and tests are in, and BS5's web Apply flow is on the requirement page. Still to build: BS3's web pages (hotlists, the requirement page's Matches tab with Apply/Applied) and its Done-when checks (rule 18 as a hotlist filter, pipeline/service tests, 50-consultant timing, recruiter-picks eval); BS4's web panel inside Apply and its 20-resume eval; then BS6 (tracker + dashboard, no bench cost). BS1 is built; its live checks wait on a test inbox app password and an Apify or TheirStack key. Still parked on `ANTHROPIC_API_KEY` credits: the C1–C3 AI evals.
