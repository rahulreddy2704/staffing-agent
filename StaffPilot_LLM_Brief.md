# StaffPilot — Project Brief for AI Assistants

> Paste this whole file into ChatGPT, Gemini or any other assistant as the first message. It describes what StaffPilot is, how it is built, what is done, what is pending and how to help.
>
> Snapshot date: **Saturday 3 Oct 2026**. Repo head: `66be931 docs: build status after C5`. Source of truth in the repo: `docs/PROJECT_PLAN.md`, `docs/architecture.md`, `docs/data-model.md`, `docs/decisions/001–015`.

---

## 1. What StaffPilot is

An AI **fulfillment engine for US staffing agencies**, built by Rahul Reddy Apur (Devfi). It is a multi-tenant SaaS web app (working name "StaffPilot").

It has two flows that share one codebase and one database:

**A. Recruiting flow (client job orders → placed candidate)**
```
Job order in → parse requirement → match candidates (own DB first) → outreach (SMS/email)
→ AI pre-screen → submittal pack → recruiter 1-click approve → interview scheduling
→ follow-up nudges until start → everything logged → KPI dashboard
```

**B. Bench Sales Module (the current priority)** — runs the other way: the agency's own consultants (on the "bench", usually H1B/OPT/GC/USC IT consultants marketed C2C) are matched to C2C requirements found on US job boards and vendor emails.
```
Dice / Indeed / LinkedIn / vendor emails → find C2C requirements → match bench consultants
→ prepare & verify (tailored resume + checks) → "Apply" button → source site → track submissions
```

**Immediate business goal:** Rahul's office wants to demo StaffPilot on **Monday 5 Oct 2026** with **real employees, real consultant data and real requirements**. The first target is to **automate the Bench Sales team**.

**North-star metrics:** time-to-submit (hours → under 30 min), submit-to-interview rate, submit-to-start rate, recruiter hours saved per week.
**Bench pilot targets (30 days):** 3x requirements reviewed per recruiter/day, +50% submissions/day, posting-to-submission under 2 h, −25% average days on bench, near-zero eligibility/duplicate rejections.

---

## 2. Non-negotiable product rules

1. **Human in the loop** — nothing goes to a client or vendor without a recruiter's approval.
2. **Multi-tenant from day one** — every row has `agency_id`; isolation enforced in Postgres (row-level security), not just in code.
3. **Everything is an event** — every action writes to the `activities` table (powers analytics/timelines).
4. **Configurable, not hardcoded** — screening questions, templates, rules live in per-agency settings.
5. **Integrations use the adapter pattern** — core never talks to Bullhorn/Ceipal/Dice etc. directly.
6. **Truthful profiles only** — resume tailoring may reword, reorder, emphasize; it never adds skills, employers, dates, certifications or projects.
7. **A human clicks the final Submit** — the portal prepares everything and opens the source page; no bot submits on a third-party site.
8. **Sources are adapters** — each job site is one `SourceAdapter`; a scraper can be swapped for a licensed API.
9. **Visa and tax terms are hard filters** — a consultant is never matched to a role their visa or tax terms (C2C/W2/1099) don't allow.
10. **No duplicate submissions** — the same consultant is never sent to the same end client twice, through any vendor.
11. The AI never sees candidate names, contact details or protected attributes when ranking.

---

## 3. Tech stack

| Layer | Choice |
|---|---|
| Frontend | Next.js 15 (App Router) + TypeScript + Tailwind + shadcn/ui (`apps/web`) |
| Backend | Python 3.12 + FastAPI (`apps/api`), managed with `uv` |
| DB | PostgreSQL 16 + pgvector; SQLAlchemy 2 + Alembic (15 migrations, `0001_foundation` → `0015_prescreen`) |
| Jobs | Celery + Redis, Celery beat for schedules |
| LLM | Claude API via one wrapper `app/ai/llm.py` (default `LLM_MODEL=claude-sonnet-5`), versioned prompts in `app/ai/prompts/` |
| Embeddings | Voyage (wrapper `app/ai/embeddings.py`) |
| SMS / Email | Twilio; SendGrid (send + inbound); IMAP/SMTP for vendor inbox and recruiter mailboxes |
| Storage | Local disk in dev; S3/R2-compatible later |
| Docs export | python-docx + WeasyPrint |
| Browser extension | Chrome Manifest V3 (`apps/extension`) — fills Dice/careers-site forms, never clicks Submit |
| Dev env | Docker Compose: `db`, `redis`, `api`, `worker`, `beat`, `web` |
| Tests | pytest (API), Playwright (web + extension), CI on GitHub Actions |
| Host machine | Windows, Docker Desktop |

**Backend module layout** (`apps/api/app/modules/`): `auth`, `candidates`, `clients`, `jobs`, `matching`, `bench`, `sources`, `requirements`, `hotlists`, `preparation`, `submissions`, `mailboxes`, `extension`, `vendors`, `outreach`, `prescreen`, `integrations`. Shared: `app/core` (config, db, tenancy, security, secrets, limits), `app/events` (activity log), `app/workers` (Celery app + schedules).

**Web pages** (`apps/web/app/(app)/`): `dashboard`, `candidates`, `bench`, `jobs`, `requirements`, `submissions`, `submittals`, `inbox`, `settings`; public pages `s/` (pre-screen chat) and `u/`.

**Commands** (Makefile, need Docker):
`make dev` (start all; web http://localhost:3000, API docs http://localhost:8000/api/docs) · `make migrate` · `make seed` (demo data) · `make test` (pytest + web typecheck/lint) · `make e2e` · `make lint` · `make shell` · evals: `make eval-parsing | eval-jobs | eval-matching | eval-tailoring | eval-replies` (need API keys).

---

## 4. Build order and status

Built one component per Claude Code session, each gated by a "Done when" checklist and five advisor sub-agents (plan-governor, code-auditor, correctness-adversary, test-and-release-verifier, scope-and-quality-guardian in `.claude/agents/`).

| # | Component | Status |
|---|---|---|
| C0 | Foundation: repo, Docker, auth (signup/login/invites, roles owner/admin/recruiter), multi-tenancy with RLS, activity log, CI | ✅ Built |
| C1 | Candidate DB + resume parsing (PDF/Word via Claude, dedupe & merge, CSV import with column mapping, search/filters, Voyage embeddings) | ✅ Built |
| C2 | Job order intake + parsing (paste/form/per-agency forwarding email; must-haves, rates, location, work auth) | ✅ Built |
| C3 | Matching engine (hard filters → vector + keyword retrieval → rules score with skill chips → Claude reranks top 30 with reasons; shortlist/reject/contact) | ✅ Built |
| BS0 | Consultant bench fields (bench status, visa, target rate, days on bench, owner, bulk update) | ✅ Built |
| BS1 | Requirement sources: vendor email inbox adapter (splits multi-requirement emails), Dice/Indeed/LinkedIn via providers (Apify/TheirStack), hash dedupe, per-source schedule (15–1440 min, default 120), settings page | ✅ Built — live inbox & live job-board checks pending credentials |
| BS2 | C2C requirement finder: classifier (C2C/W2/1099, visa allowed/blocked, no-third-party), vendor/end-client/apply-method extraction, cross-source dedupe groups, freshness, feed with filters | ✅ Built — 100% on 50 labelled postings |
| BS3 | Bench matching + daily hotlist (requirement→consultants and consultant→requirements; visa/tax/rate/location hard filters; daily hotlist at 11:00 UTC) | ✅ Built — AI-ranked check waits on Claude credits |
| BS4 | Prepare & verify panel: tailored resume with side-by-side diff (blocks any invented item), editable (PATCH) and approvable; DOCX/PDF export; verification checklist (visa, tax terms, rate, location, duplicate end client, resume freshness, RTR/consent, must-have skills); override with logged reason | ✅ Built — real-Claude tailoring eval pending |
| BS5 | Apply button: opens prepare panel, then Apply on portal (opens posting + downloads tailored resume) / LinkedIn / Email vendor from recruiter's mailbox; "Applied?" → Applied tab + submission row; duplicate end-client block; Chrome extension | ✅ Built — live mailbox send pending app password |
| BS6 | Submission tracker (ready → applied → vendor acknowledged → interview → placed/rejected, 48 h follow-up reminder, vendor stats) + bench dashboard (no bench cost, by decision), CSV export, weekly owner email | ✅ Built |
| C4 | Candidate outreach by SMS + email, replies, inbox, opt-out compliance, AI reply classification | ✅ Built — live Twilio/SendGrid inbound and AI reply eval pending |
| C5 | AI pre-screen: public chat link, knockout rules, results on the job | ✅ Built — real-Claude check pending |
| **C6** | Submittal pack + approval queue | ⏭ **Next (not started)** |
| C7 | KPI dashboard + analytics | Planned |
| C8–C13 | Interview scheduling, follow-up nudges, DB reactivation, ATS integrations, settings/onboarding/billing, hardening | Planned (v2) |

**Milestones:** M1 Internal demo (C0–C3) ✅ · **M1.5 Bench pilot (BS0–BS6) — code done, needs live credentials + real data** · M2 Pilot-ready MVP (C4–C7) · M3 Full workflow (C8–C10) · M4 Sellable SaaS (C11–C13).

---

## 5. What is pending / known gaps (as of 3 Oct 2026)

**Credentials and config (nothing AI-powered has run against real Claude yet):**
- `ANTHROPIC_API_KEY` and `VOYAGE_API_KEY` are empty in `.env` (each currently holds a single space — must be removed). Without them: resume/JD parsing and tailoring can't run; matching falls back to rules + keyword search.
- `SECRET_KEY`, `SECRETS_ENCRYPTION_KEY` empty (fine in development; needed for production).
- `EMAIL_BACKEND=console` — emails are printed to logs, not sent.
- No vendor inbox app password (BS1 live), no recruiter mailbox app password (BS5 live send), no Apify/TheirStack key (job boards), no Twilio number / SendGrid inbound route (C4).

**Domain-expert feedback (30 Sep) not yet built:**
1. Tailor only consultants who match 70–100% (not every resume). — *not implemented*
2. Recruiter can edit the tailored resume in the Apply panel. — *API supports edit (PATCH); confirm in UI*
3. Requirement data refreshes every 1 hour. — *configurable now: set each source's schedule to 60 min*
4. Bench team is emailed on each refresh. — *not implemented*
Open questions: below-70% handling, is 90%+ sent as-is, working hours vs 24 h refresh, who gets emails and when.

**Housekeeping:** `claude/build-status.md` in the claude.ai project is stale (28 Sep); repo `docs/PROJECT_PLAN.md` is current.

---

## 6. Key data model (simplified)

- `agencies`, `users` (roles), `activities` (event log)
- `candidates` (+ bench fields: `is_bench`, bench status `on_bench/marketing/…`, visa, tax terms, target rate, bench start date, owner, location prefs), resumes, embeddings
- `clients`, `vendors`
- `job_orders` with `kind` = client job order **or** `external_requirement` (bench requirement: tax terms, visa allowed/blocked, vendor, end client, apply method, posting URL, `dedupe_group_id`, expiry)
- `requirement_sources`, raw postings (hashed)
- matches (score, reasons, skill chips, decisions), hotlists
- tailored resumes, verifications, overrides, RTR records
- `submissions` (status pipeline, vendor, end client), mailboxes
- outreach messages/threads, opt-outs; pre-screen sessions and answers

Full detail: `docs/data-model.md`.

---

## 7. How to help on this project (instructions for the assistant)

- Treat `docs/PROJECT_PLAN.md` as binding: respect scope, goals and the rules in Section 2. Don't propose new dependencies or rewrites unless necessary.
- When explaining an error, ask for: the exact command, the full traceback, the file path and the relevant `docker compose logs <service>` output.
- Commands run inside Docker on Windows (`make …` or `docker compose run --rm api …`).
- Any AI call must go through `app/ai/llm.py`; any embedding through `app/ai/embeddings.py`.
- Every new table must carry `agency_id` and RLS; every action must log an activity.
- Never suggest auto-submitting on third-party sites or adding facts to resumes.
- Report results with: what changed, why, files touched, checks run and their real output, remaining risks.