# StaffPilot — AI Fulfillment Engine for Staffing Agencies

> Working name. Replace "StaffPilot" everywhere once you choose a brand.

## 1. What We Are Building

An AI system that takes a staffing agency's **job order to a submitted, interviewed and started candidate**, with as little manual work as possible.

**Core flow**

```
Job order in → Parse requirement → Match candidates (own DB first) → Outreach (SMS/email)
→ AI pre-screen → Submittal pack → Recruiter 1-click approve → Interview scheduling
→ Follow-up nudges until start → Everything logged → KPI dashboard
```

**Gaps this solves:** slow response to job orders, manual sourcing and screening, unused candidate database, candidate ghosting, scheduling back-and-forth, admin data entry, no KPI tracking.

**North-star metrics**

- Time-to-submit (goal: hours → under 30 minutes)
- Submit-to-interview rate
- Submit-to-start rate
- Recruiter hours saved per week

**Product rules**

1. **Human in the loop:** nothing goes to a client without a recruiter's approval.
2. **Multi-tenant from day one:** every row belongs to an `agency_id`.
3. **Everything is an event:** every action writes to the `activities` table, which powers analytics.
4. **Configurable, not hardcoded:** screening questions, templates and rules live in per-agency settings.
5. **Integrations use the adapter pattern:** the core never talks to Bullhorn, Ceipal or others directly.

---

## 2. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | Next.js 15 (App Router) + TypeScript + Tailwind + shadcn/ui | Fast UI, good defaults |
| Backend API | Python 3.12 + FastAPI | Best ecosystem for AI and resume parsing |
| Database | PostgreSQL 16 + pgvector | Relational data and vector search in one DB |
| ORM / migrations | SQLAlchemy 2 + Alembic | Standard, typed |
| Background jobs | Celery + Redis (or `arq`) | Outreach, parsing, follow-ups, schedules |
| LLM | Claude API (behind an `ai/llm.py` wrapper) | Parsing, screening, write-ups; easy to swap |
| Embeddings | Voyage or OpenAI embeddings (behind a wrapper) | Candidate and job matching |
| SMS | Twilio | Outreach and pre-screen links |
| Email | SendGrid (sending) + Nylas or Gmail/Outlook API (inbox, calendar) | Outreach, job-order intake, scheduling |
| File storage | S3-compatible (AWS S3 / Cloudflare R2) | Resumes, submittal PDFs |
| Documents | `python-docx` + WeasyPrint | Formatted resumes and submittals |
| Auth | JWT (FastAPI) or Clerk | Org and role support |
| Billing | Stripe | Per-seat subscriptions |
| Local dev | Docker Compose | One command brings up everything |
| Testing | pytest, Playwright | API and end-to-end tests |

---

## 3. Project File Structure

```
staffpilot/
├── CLAUDE.md                     # Rules for Claude Code (see Section 6)
├── README.md
├── docker-compose.yml            # postgres(pgvector), redis, api, worker, web
├── .env.example
├── Makefile                      # make dev / test / migrate / seed
│
├── docs/
│   ├── PROJECT_PLAN.md           # this file
│   ├── architecture.md
│   ├── data-model.md
│   └── decisions/                # short ADRs: 001-stack.md, 002-tenancy.md ...
│
├── apps/
│   ├── api/                      # FastAPI backend
│   │   ├── pyproject.toml
│   │   ├── alembic.ini
│   │   ├── migrations/
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── core/
│   │   │   │   ├── config.py         # env settings
│   │   │   │   ├── db.py             # session, base model
│   │   │   │   ├── security.py       # auth, JWT, password hashing
│   │   │   │   ├── tenancy.py        # agency_id scoping dependency
│   │   │   │   └── storage.py        # S3 upload/download
│   │   │   ├── ai/
│   │   │   │   ├── llm.py            # single LLM client wrapper
│   │   │   │   ├── embeddings.py
│   │   │   │   ├── prompts/          # versioned prompt files (.md / .txt)
│   │   │   │   └── schemas.py        # structured-output schemas
│   │   │   ├── events/
│   │   │   │   └── activity.py       # log_activity(...) used everywhere
│   │   │   ├── modules/
│   │   │   │   ├── auth/             # users, agencies, roles, invites
│   │   │   │   ├── candidates/       # CRUD, resume upload, parsing, import
│   │   │   │   ├── clients/          # client companies and contacts
│   │   │   │   ├── jobs/             # job orders, intake (form, email, paste)
│   │   │   │   ├── matching/         # filter + vector + LLM rerank
│   │   │   │   ├── outreach/         # templates, SMS/email send, replies, opt-out
│   │   │   │   ├── screening/        # AI pre-screen chat, scoring
│   │   │   │   ├── submittals/       # pack generator, approval queue, send
│   │   │   │   ├── scheduling/       # interview slots, calendar invites  (v2)
│   │   │   │   ├── followups/        # nudges until start               (v2)
│   │   │   │   ├── reactivation/     # re-engage old candidates         (v2)
│   │   │   │   ├── analytics/        # KPIs from activities table
│   │   │   │   ├── settings/         # per-agency config
│   │   │   │   ├── billing/          # Stripe                           (v2)
│   │   │   │   └── integrations/
│   │   │   │       ├── ats/
│   │   │   │       │   ├── base.py       # ATSAdapter interface
│   │   │   │       │   ├── bullhorn.py
│   │   │   │       │   ├── ceipal.py
│   │   │   │       │   └── jobdiva.py
│   │   │   │       ├── email_inbox.py
│   │   │   │       └── job_boards.py     # (later)
│   │   │   └── workers/
│   │   │       ├── celery_app.py
│   │   │       └── schedules.py          # periodic jobs
│   │   └── tests/
│   │       ├── conftest.py
│   │       ├── fixtures/                 # sample resumes, JDs
│   │       └── modules/<module>/test_*.py
│   │
│   └── web/                      # Next.js frontend
│       ├── package.json
│       ├── app/
│       │   ├── (auth)/login/page.tsx
│       │   ├── (auth)/signup/page.tsx
│       │   ├── (app)/layout.tsx          # sidebar, org switcher
│       │   ├── (app)/dashboard/page.tsx
│       │   ├── (app)/jobs/page.tsx
│       │   ├── (app)/jobs/new/page.tsx
│       │   ├── (app)/jobs/[id]/page.tsx  # matches, outreach, screenings, submittals
│       │   ├── (app)/candidates/page.tsx
│       │   ├── (app)/candidates/[id]/page.tsx
│       │   ├── (app)/submittals/page.tsx # approval queue
│       │   ├── (app)/inbox/page.tsx      # candidate replies
│       │   ├── (app)/settings/...        # team, templates, screening, integrations
│       │   └── s/[token]/page.tsx        # PUBLIC candidate pre-screen chat
│       ├── components/
│       │   ├── ui/                       # shadcn
│       │   ├── jobs/  candidates/  submittals/  dashboard/
│       ├── lib/
│       │   ├── api.ts                    # typed API client
│       │   └── auth.ts
│       └── tests/e2e/
│
└── scripts/
    ├── seed.py                   # demo agency, 200 candidates, 10 jobs
    └── import_candidates_csv.py
```

**Each backend module follows the same pattern:**

```
modules/<name>/
├── router.py      # FastAPI endpoints
├── service.py     # business logic (no HTTP here)
├── models.py      # SQLAlchemy tables
├── schemas.py     # Pydantic request/response
├── tasks.py       # Celery tasks (if any)
└── README.md      # what this module does, key decisions
```

---

## 4. Core Data Model

Every table has `id (uuid)`, `agency_id`, `created_at`, `updated_at`.

| Table | Key fields |
|---|---|
| `agencies` | name, plan, settings (jsonb) |
| `users` | email, name, role (`owner`, `admin`, `recruiter`), agency_id |
| `candidates` | name, email, phone, location, work_auth, skills[], years_exp, title, rate_expectation, availability, source, status, sms_opt_in, email_opt_out, last_contacted_at |
| `candidate_resumes` | candidate_id, file_url, raw_text, parsed_json, version |
| `candidate_embeddings` | candidate_id, embedding (vector), model |
| `clients` | company name, contacts (jsonb), notes |
| `job_orders` | client_id, title, description_raw, parsed_json, must_have_skills[], nice_to_have[], location, remote_type, bill_rate, pay_rate_max, work_auth_allowed[], openings, priority, status, received_at, owner_user_id |
| `job_embeddings` | job_id, embedding |
| `matches` | job_id, candidate_id, score, reasons (jsonb), rank, status |
| `outreach_messages` | candidate_id, job_id, channel (sms/email), direction (in/out), body, status, sent_at |
| `screenings` | candidate_id, job_id, token, transcript (jsonb), answers (jsonb), score, summary, status |
| `submittals` | job_id, candidate_id, resume_file_url, writeup, status (`draft`, `pending_approval`, `approved`, `sent`, `rejected`), approved_by, sent_at |
| `interviews` | submittal_id, scheduled_at, type, status (v2) |
| `placements` | submittal_id, start_date, bill_rate, pay_rate, status (v2) |
| `templates` | type, channel, name, body |
| `activities` | actor (user/system/ai), entity_type, entity_id, action, metadata (jsonb), occurred_at |

---

## 5. Build Order: Component by Component

Build **one component per Claude Code session**. Each component must pass its "Done when" checklist before you move to the next.

| # | Component | Phase | Est. time |
|---|---|---|---|
| C0 | Foundation (repo, Docker, auth, multi-tenancy, activity log) | MVP | 3–4 days |
| C1 | Candidate database + resume parsing | MVP | 4–5 days |
| C2 | Job order intake + parsing | MVP | 3 days |
| C3 | Matching engine | MVP | 4–5 days |
| C4 | Candidate outreach (SMS + email) | MVP | 4 days |
| C5 | AI pre-screen | MVP | 4–5 days |
| C6 | Submittal pack + approval queue | MVP | 4 days |
| C7 | KPI dashboard + analytics | MVP | 3 days |
| C8 | Interview scheduling | v2 | 3–4 days |
| C9 | Follow-up nudges (submit → start) | v2 | 3 days |
| C10 | Candidate database reactivation | v2 | 2–3 days |
| C11 | ATS integrations (Bullhorn first) | v2 | 5–7 days |
| C12 | Agency settings, onboarding, billing | v2 | 4 days |
| C13 | Hardening: security, audit, monitoring | v2 | 3–4 days |

**MVP = C0–C7** (about 5–6 weeks solo with Claude Code). That is enough to pilot with 1–2 agencies.

---

### C0 — Foundation

**Goal:** a running skeleton with login, agencies, users and the activity log.

**Features**

- Monorepo with Docker Compose (Postgres + pgvector, Redis, API, worker, web)
- Agency signup → first user becomes `owner`; invite recruiters by email
- JWT auth, roles (`owner`, `admin`, `recruiter`)
- `tenancy.py` dependency that scopes every query by `agency_id`
- `log_activity()` helper + `activities` table
- `ai/llm.py` wrapper with retries, timeout, token logging, structured JSON output
- Health check, CORS, env config, Makefile, pytest + CI (GitHub Actions)
- Next.js app shell: login, signup, sidebar layout, empty pages

**Done when**

- [ ] `make dev` starts everything; `make test` passes
- [ ] A user from Agency A can never read Agency B's data (tested)
- [ ] Login → dashboard works in the browser
- [ ] Every create/update writes an activity row

---

### C1 — Candidate Database + Resume Parsing

**Goal:** get the agency's candidates in, parsed and searchable.

**Features**

- Upload one or many resumes (PDF, DOCX); store in S3
- Extract text → LLM parses to structured JSON (name, contact, title, skills, years of experience, work history, education, certifications, location, work authorization if stated)
- Deduplicate by email, phone or name + fuzzy match; merge versions
- CSV bulk import (from any ATS export) with column mapping
- Generate a candidate embedding (summary + skills + titles)
- Candidate list: search, filters (skills, location, work auth, status, last contacted)
- Candidate profile page: parsed fields (editable), resume viewer, activity timeline
- Parsing runs as a background task with status (`queued`, `parsed`, `failed`)

**Done when**

- [ ] 50 sample resumes upload and parse with over 90% field accuracy on a test set
- [ ] Duplicates are merged, not created twice
- [ ] Filters and keyword search return correct results
- [ ] Failed parses show an error and can be retried

---

### C2 — Job Order Intake + Parsing

**Goal:** a job order goes from "received" to "structured" in seconds.

**Features**

- Three intake paths:
  1. Manual form
  2. Paste a job description (raw text)
  3. Forwarding email address (e.g. `jobs+<agency>@inbound.staffpilot.io`) → parsed into a job
- LLM extracts: title, must-have vs nice-to-have skills, years of experience, location, remote/hybrid/onsite, duration, bill/pay rate, work authorization allowed, interview process, client
- Recruiter reviews and edits parsed fields before activating
- Job priority + owner assignment
- `received_at` timestamp (the start of the time-to-submit clock)
- Job list + job detail page (tabs: Overview, Matches, Outreach, Screenings, Submittals)

**Done when**

- [ ] A pasted JD becomes a structured job in under 15 seconds
- [ ] A forwarded email creates a draft job automatically
- [ ] Parsed must-haves match a human review on 20 sample JDs

---

### C3 — Matching Engine

**Goal:** the top 20 best candidates for a job, with reasons, in under 10 seconds.

**Features**

- Three-stage matching:
  1. **Hard filters:** work authorization, location/remote, rate ceiling, status (not placed, not opted out)
  2. **Vector search:** job embedding vs candidate embeddings (pgvector), top 100
  3. **LLM rerank:** score each of the top 30 from 0 to 100 with reasons ("has 6 yrs Java, missing AWS")
- Must-have skill coverage shown as chips (✓ / ✗)
- Recruiter actions per match: shortlist, reject (with reason), "contact now"
- Rejection reasons are stored to improve ranking later
- Auto-run matching when a job is activated
- **Fairness:** never use name, age, gender, photo, or other protected attributes in scoring; the prompt and code enforce this

**Done when**

- [ ] Matching runs automatically on job activation
- [ ] Results are ranked with clear reasons
- [ ] On 10 test jobs, the recruiter's top-5 pick is in the system's top 10 at least 70% of the time

---

### C4 — Candidate Outreach (SMS + Email)

**Goal:** reach shortlisted candidates within minutes, personalized.

**Features**

- Templates per agency with variables (`{{first_name}}`, `{{job_title}}`, `{{rate}}`, `{{location}}`)
- AI-personalized first message (short, references the candidate's actual experience)
- Bulk "contact top N" from the matches tab
- Channels: SMS (Twilio), email (SendGrid); choose per candidate based on consent
- Inbound replies → threaded conversation in the job and candidate view + a unified Inbox page
- AI classifies replies: `interested`, `not interested`, `question`, `wrong number`, `opt-out`
- "Interested" → automatically send the pre-screen link (C5)
- **Compliance:** STOP/UNSUBSCRIBE handling, quiet hours (candidate's local time), per-candidate send limits, opt-out flags respected everywhere (TCPA and CAN-SPAM)

**Done when**

- [ ] A recruiter can contact 20 candidates in one click
- [ ] Replies appear in under 1 minute and are classified correctly on a test set
- [ ] STOP immediately blocks all future SMS to that number (tested)

---

### C5 — AI Pre-Screen

**Goal:** qualify interested candidates automatically, 24/7.

**Features**

- Secure, tokenized public link: `/s/[token]` (mobile-first chat, no login)
- Screening script built from: agency default questions + job-specific must-haves
  - Confirm interest and availability / notice period
  - Rate expectation vs job's pay range
  - Work authorization and location / relocation
  - 3–5 skill-depth questions generated from the job's must-haves
  - Right to represent (important for C2C / staffing submittals)
- AI follows up on vague answers, stays on topic, and never makes promises about pay or offers
- Output: structured answers, a 0–100 fit score, a red-flag list, and a 5-line summary for the recruiter
- Knockout rules (e.g. rate way above max, no valid work auth) → polite close + flag
- Recruiter can view the full transcript
- Optional later: voice pre-screen (phone call via AI voice)

**Done when**

- [ ] A candidate can finish a screen on mobile in under 5 minutes
- [ ] Summary and score appear on the job page when the screen completes
- [ ] Knockout rules work on test cases

---

### C6 — Submittal Pack + Approval Queue

**Goal:** a client-ready submittal in one click.

**Features**

- Generate a **formatted resume** from the agency's branded template (DOCX + PDF)
  - Remove candidate contact details (the agency owns the relationship)
  - Consistent formatting; no invented content (only reformatting and summarizing)
- Generate a **submittal write-up**: why this candidate fits, skills vs requirements table, rate, availability, work auth, screening highlights
- Approval queue page: all `pending_approval` submittals, with preview, edit and approve/reject
- On approve: email to the client contact (from the recruiter's address) or download for portal/VMS upload
- Status tracking: `sent` → `client_reviewing` → `interview` / `rejected`
- Duplicate-submission guard (same candidate + same client within X days)
- Stops the time-to-submit clock (`job.received_at` → `submittal.sent_at`)

**Done when**

- [ ] Submittal pack generates in under 30 seconds
- [ ] No hallucinated experience (checked against source resume on 20 tests)
- [ ] Approve → email sent → activity logged → status updated

---

### C7 — KPI Dashboard + Analytics

**Goal:** owners see exactly where time and money go.

**Features**

- All metrics computed from the `activities` table + core tables
- Agency dashboard:
  - Time-to-submit (median, trend)
  - Funnel: matched → contacted → replied → screened → submitted → interview → start
  - Submittals per recruiter per week
  - Response rate by channel and template
  - Jobs with zero submittals after 24 hours (alert list)
- Recruiter view: my jobs, my queue, my numbers
- Filters: date range, recruiter, client, job
- Weekly email summary to owners
- CSV export

**Done when**

- [ ] Numbers match a manual count on seeded data
- [ ] Dashboard loads in under 2 seconds with 10K activities

---

### C8 — Interview Scheduling (v2)

- Connect recruiter calendar (Google / Outlook via Nylas or native APIs)
- Collect client interview slots → send candidate a pick-a-time link (SMS/email)
- Auto-create calendar invites for all parties; reminders 24h and 1h before
- Reschedule and cancel flows; no-show tracking

**Done when:** a candidate books a slot from a text message and all calendars update.

---

### C9 — Follow-Up Nudges: Submit → Start (v2)

- Rules engine: "if no candidate reply in 24h → nudge", "2 days before start → confirm", "day 1 → check-in"
- Client follow-up reminders for recruiters ("no feedback on submittal in 48h")
- Ghosting risk flag (no reply plus multiple nudges)
- All rules editable per agency in settings

**Done when:** rules fire on schedule, stop when the candidate replies, and appear in the timeline.

---

### C10 — Candidate Database Reactivation (v2)

- Find past candidates not contacted in X months who match open jobs
- "Are you open to roles?" campaigns with availability-update links
- Refresh candidate data (rate, availability, new resume) from replies
- Report: how many roles were filled from existing candidates vs new sourcing

---

### C11 — ATS Integrations (v2)

- `ATSAdapter` interface: `pull_candidates`, `pull_jobs`, `push_submittal`, `push_activity`, `push_note`
- Bullhorn first, then Ceipal, JobDiva
- Two-way sync with conflict rules (ATS is source of truth for records; StaffPilot adds activities and notes)
- Sync status and error log page

---

### C12 — Agency Settings, Onboarding, Billing (v2)

- Settings: team, roles, templates, screening questions, knockout rules, branding (logo, resume template), quiet hours, integrations
- Guided onboarding: import candidates → add first job → see matches (under 15 minutes)
- Stripe: per-recruiter-seat plans, trial, usage limits (SMS, AI calls)

---

### C13 — Hardening (v2)

- Rate limiting, input validation, file virus scanning
- PII encryption at rest for sensitive fields; data retention and deletion requests
- Full AI audit log (prompt version, model, input/output hashes)
- Error monitoring (Sentry), logs, uptime alerts, daily backups
- Load test: 50 recruiters, 100K candidates

---

## 6. CLAUDE.md (put this in the repo root)

```markdown
# CLAUDE.md — StaffPilot

## Project
AI fulfillment engine for US staffing agencies: job order → match → outreach →
pre-screen → submittal → schedule → follow-up → analytics. Full plan: docs/PROJECT_PLAN.md

## Stack
- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Celery + Redis, Postgres 16 + pgvector
- Frontend: Next.js 15 App Router, TypeScript, Tailwind, shadcn/ui
- AI: all LLM calls go through apps/api/app/ai/llm.py. Prompts live in app/ai/prompts/.

## Rules
1. Multi-tenant: every table has agency_id; every query uses the tenancy dependency. Never skip it.
2. Every create/update/send action calls log_activity().
3. Module layout: router.py (HTTP only), service.py (logic), models.py, schemas.py, tasks.py.
4. No business logic in routers. No direct vendor calls outside integrations/ or ai/.
5. Slow work (parsing, embeddings, sending, LLM calls in bulk) runs in Celery tasks.
6. LLM outputs must be validated against Pydantic schemas. Never invent candidate experience.
7. Never use protected attributes (name, age, gender, race, photo) in matching or scoring.
8. Respect opt-outs (sms_opt_in, email_opt_out) in every outreach path.
9. Write tests for every service function. Run `make test` before saying a task is done.
10. Create an Alembic migration for every model change.
11. Keep secrets in .env; update .env.example when adding a variable.

## Commands
- make dev      # start all services
- make test     # run backend + frontend tests
- make migrate  # apply migrations
- make seed     # load demo data

## Current focus
Component: <C0 | C1 | ...>  (update this line each session)
```

---

## 7. How to Build Each Component with Claude Code

For each component, start a fresh Claude Code session and paste:

```
Read CLAUDE.md and docs/PROJECT_PLAN.md.
We are building component <C#> — <name> only. Do not start other components.

1. Summarize the goal and list the files you will create or change.
2. Propose the data model changes and API endpoints. Wait for my OK.
3. Build backend first (models, migration, service, router, tasks, tests).
4. Then build the frontend pages and components.
5. Run all tests and fix failures.
6. Walk through the "Done when" checklist and show proof for each item.
7. Update the module README.md and the "Current focus" line in CLAUDE.md.
```

**After each component:**

- [ ] All tests pass
- [ ] "Done when" checklist is complete
- [ ] Commit with message `feat(C#): <component name>`
- [ ] Try it manually in the browser with seeded data
- [ ] Note anything deferred in `docs/decisions/`

---

## 8. Milestones

| Milestone | Components | Outcome |
|---|---|---|
| **M1 — Internal demo** | C0–C3 | Upload candidates, paste a JD, see ranked matches |
| **M2 — Pilot-ready MVP** | C4–C7 | Full job → submittal flow with dashboard; onboard 1–2 pilot agencies |
| **M3 — Full workflow** | C8–C10 | Scheduling, follow-ups, reactivation; measure time-to-submit and starts |
| **M4 — Sellable SaaS** | C11–C13 | ATS sync, self-serve onboarding, billing, hardened for scale |

---

## 9. Pilot Success Criteria (measure before and after)

| Metric | Baseline (ask the agency) | Target after 30 days |
|---|---|---|
| Median time-to-submit | ___ hours | under 1 hour |
| Submittals per recruiter per week | ___ | +50% |
| Candidate reply rate | ___ % | +30% |
| Recruiter admin hours per week | ___ | −10 hours |
| Starts per month | ___ | +20% |
