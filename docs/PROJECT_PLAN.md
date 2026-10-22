# StaffPilot — AI Fulfillment Engine for Staffing Agencies

> Working name. Replace "StaffPilot" everywhere once you choose a brand.
>
> **Status (2026-10-09):** C0–C3, the Bench Sales Module BS0–BS6, C4, C5, C6 and BS7 (the Recruitment switch and the `bench_sales` role, ADR 017) are built. Still waiting on credentials: the live inbox and job-board checks (BS1), a live mailbox send (BS5), a live Twilio number and SendGrid inbound route (C4), and the real-Claude evals (C1–C3, BS3, BS4, C4, C5, C6). **Next: C7–C13** (Section 5).

## Completion audit — 2026-10-21

The historical status above is not a release verdict. The current completion work covers the
existing roadmap, in milestone order, with no new dependencies or sensitive data collection.

| Area | Verified source state | Closure evidence required |
|---|---|---|
| C0–C7, BS0–BS7, C9 | Implementations and tests exist | Fresh backend, frontend, extension and browser checks; live-provider checks separately |
| C8 | Scheduling backend plus candidate booking, recruiter interview and calendar settings pages implemented | Booking/change/cancel browser coverage and live calendar-provider checks |
| C10 | Campaign preview/send, expiring candidate response links, audited updates and recruiter/candidate pages implemented | Focused tenant/idempotency/opt-out tests; inbox reply attribution remains incomplete |
| C11 | Candidate/job upserts, safe sync locking, truthful adapter status and settings UI implemented | Live transports, outbound integration and provider contract checks remain external/incomplete |
| C12 | Billing, branding and onboarding pages implemented; AI metering now uses the signed call agency explicitly | 18 AI unit tests pass; DB-backed seat/webhook/quota tests blocked by unavailable local PostgreSQL; concurrent quota reservation semantics and live Stripe verification remain |
| C13 | Hardening code exists; release evidence incomplete | Scanner, recovery and monitoring checks; 100K candidates/50 recruiters on staging; business/legal review remains external |

Sequence: establish baseline; close demonstrated failures and C8; finish C10, C11 and C12;
verify C13; independently review and record evidence. Every completed slice updates this plan,
architecture/data-model documentation where relevant, `Build Status.docx`, and Repomix.
Required checks: `make test`, `make e2e`, backend Ruff lint/format, web production build,
extension typecheck/build/tests, plus focused regressions. Native equivalents are acceptable
when Docker/make are unavailable; record failures and missing prerequisites explicitly.
Do not mark fake-provider results as live integration evidence. No production sends, charges,
deletion jobs or deployment are part of local verification. Preserve existing migrations/data
on rollback; disable new actions and revert application code instead of reversing sent work.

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
Pilot: no SSN/DOB/passport/bank/visa-document storage. Volume-level encryption covers the remaining PII. Field-level encryption is required before any of these fields are added.

### Added feature: Bench Sales Module (build first)

Alongside the recruiting flow above, StaffPilot adds a **Bench Sales Module** for the bench sales team. It runs the other way: the agency's own consultants → C2C requirements found on US job sites → apply.

```
Dice / Indeed / LinkedIn / vendor emails → Find C2C requirements → Match bench consultants
→ Prepare & verify (tailored resume + checks) → "Apply" button → source site → Track submissions
```

- **Added, not a replacement:** same codebase, same `candidates` and `job_orders` tables, a "Bench Sales" section in the menu, switchable per agency.
- **Built right after C3, before C4** (Section 5.1). C4–C13 then continue as planned and reuse the module's pieces.

**Bench module rules**

6. **Truthful profiles only:** tailoring may reword, reorder and emphasize; it never adds skills, employers, dates, certifications or projects.
7. **A human clicks the final submit:** the portal prepares everything and opens the source page; no bot submits on a third-party site.
8. **Sources are adapters:** each site is one adapter behind `SourceAdapter`, so a scraper can be swapped for a licensed API without touching the rest.
9. **Visa and tax terms are hard filters:** a consultant is never matched to a role their visa or tax terms don't allow.
10. **No duplicate submissions:** the same consultant is never sent to the same end client twice, through any vendor.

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

**Bench Sales Module additions**

```
apps/api/app/modules/
├── bench/                   # BS0 bench fields, BS3 hotlists
├── sources/                 # BS1 SourceAdapter, scheduler, source settings
│   └── adapters/
│       ├── base.py
│       ├── email_inbox.py   # vendor requirement emails (Gmail / Outlook API)
│       ├── dice.py
│       ├── indeed.py
│       └── linkedin.py
├── requirements/            # BS2 C2C classifier, dedupe, feed (extends jobs/)
├── preparation/             # BS4 tailored resume + verification checklist
├── submissions/             # BS5 apply, BS6 tracker
├── mailboxes/               # BS5 recruiter's own outgoing mailbox (vendor emails)
├── extension/               # BS5 Chrome extension tokens and API
└── vendors/                 # vendor records and stats

apps/extension/              # BS5 step 2: Chrome extension (Manifest V3, TypeScript)
├── manifest.json
└── src/ (content/, background/, popup/)

apps/web/app/(app)/
├── bench/                   # consultants on bench, hotlists
├── requirements/            # C2C requirement feed
├── requirements/[id]/       # reuses the job detail + Matches tab, with Apply
├── submissions/             # submission tracker
└── settings/sources/        # source configuration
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

**Bench Sales Module additions**

| Table | Change / key fields |
|---|---|
| `candidates` (extend) | is_bench, bench_status (`on_bench`, `marketing`, `submitted`, `interviewing`, `placed`, `paused`), bench_since, visa_type (H1B, OPT, STEM-OPT, GC, USC, EAD, TN), visa_expiry, target_rate_min, target_rate_max, tax_terms_ok[] (C2C, W2, 1099), relocation_ok, preferred_locations[], remote_only, marketing_owner_user_id |
| `job_orders` (extend) | kind (`client_job_order`, `external_requirement`), source_id, raw_posting_id, external_id, posting_url, posted_at, expires_at, tax_terms[], visa_allowed[], visa_blocked[], third_party_ok, is_c2c, c2c_confidence, vendor_id, vendor_contact_email, end_client, apply_method (`email`, `portal`, `easy_apply`, `unknown`), dedupe_group_id |
| `sources` (new) | name, adapter, provider, config (jsonb), schedule, enabled, last_run_at, last_status |
| `raw_postings` (new) | source_id, external_id, url, title, company, body, posted_at, fetched_at, hash |
| `vendors` (new) | company, domain, contacts (jsonb), tier, response_rate, notes |
| `tailored_resumes` (new) | candidate_id, job_id, base_resume_id, content (jsonb), diff (jsonb), file_url, status (`draft`, `approved`) |
| `verifications` (new) | candidate_id, job_id, checks (jsonb: name, passed, detail), passed_all, overridden_by, override_reason |
| `submissions` (new) | candidate_id, job_id, vendor_id, end_client, method, tailored_resume_id, rate_submitted, rtr_confirmed_at, status (`ready`, `applied`, `vendor_ack`, `interview`, `rejected`, `placed`, `withdrawn`), applied_by, applied_at, applied_via, status_changed_at |
| `submission_emails` (new, BS5) | submission_id, sender_user_id, to, cc, subject, body, attachment, status (`queued`, `sent`, `failed`), message_id, error, sent_at |
| `user_mailboxes` (new, BS5) | user_id, from_email, smtp_host, smtp_port, security, username, secret (encrypted), verified_at, last_error |
| `extension_tokens` (new, BS5) | user_id, label, token_hash, expires_at, last_used_at, revoked_at |

---

## 5. Build Order: Component by Component

Build **one component per Claude Code session**. Each component must pass its "Done when" checklist before you move to the next.

| # | Component | Phase | Est. time | Status |
|---|---|---|---|---|
| C0 | Foundation (repo, Docker, auth, multi-tenancy, activity log) | MVP | 3–4 days | ✅ Built |
| C1 | Candidate database + resume parsing | MVP | 4–5 days | ✅ Built |
| C2 | Job order intake + parsing | MVP | 3 days | ✅ Built |
| C3 | Matching engine | MVP | 4–5 days | ✅ Built |
| **BS0** | **Bench:** consultant bench fields | Bench | 1–2 days | ✅ Built |
| **BS1** | **Bench:** requirement sources (email inbox + job boards) | Bench | 5–7 days | ✅ Built (live checks pending) |
| **BS2** | **Bench:** C2C requirement finder | Bench | 4–5 days | ✅ Built |
| **BS3** | **Bench:** bench matching + daily hotlist | Bench | 3–4 days | ✅ Built (AI-ranked checks wait on Claude credits) |
| **BS4** | **Bench:** prepare & verify panel | Bench | 4–5 days | ✅ Built (the real-Claude tailoring check waits on credits) |
| **BS5** | **Bench:** Apply button (+ Chrome extension) | Bench | 5–7 days | ✅ Built (live mailbox send and live Dice check pending) |
| **BS6** | **Bench:** submission tracker + bench dashboard | Bench | 3–4 days | ✅ Built (no bench cost, by the user's decision) |
| **BS7** | **Bench:** Recruitment switch + bench_sales role (ADR 017) | Bench | 1 day | ✅ Built |
| C4 | Candidate outreach (SMS + email) | MVP | 4 days | ✅ Built (live Twilio check and the AI reply eval pending) |
| C5 | AI pre-screen | MVP | 4–5 days | ✅ Built (the real-Claude check of skill questions and follow-ups pending) |
| C6 | Submittal pack + approval queue | MVP | 4 days | ✅ Built (the real-Claude write-up check pending) |
| C7 | KPI dashboard + analytics | MVP | 3 days | |
| C8 | Interview scheduling | v2 | 3–4 days | |
| C9 | Follow-up nudges (submit → start) | v2 | 3 days | |
| C10 | Candidate database reactivation | v2 | 2–3 days | |
| C11 | ATS integrations (Bullhorn first) | v2 | 5–7 days | |
| C12 | Agency settings, onboarding, billing | v2 | 4 days | |
| C13 | Hardening: security, audit, monitoring | v2 | 3–4 days | |

**Build order:** C0–C3 ✅ → **BS0–BS6 (Bench Sales Module, about 5–6 weeks)** → C4–C13 as planned.

**Bench pilot = C0–C3 + BS0–BS6.** Recruiting **MVP = C0–C7** (about 5–6 weeks solo with Claude Code, less with the Bench pieces reused). That is enough to pilot with 1–2 agencies.

---

## 5.1 Bench Sales Module (build first)

**Who it's for:** the bench sales team, who today find C2C requirements on job sites by hand, match consultants, edit resumes and apply one by one.

**Build tip:** do the vendor-email path end to end first (BS1 email adapter → BS2 → BS3 → BS4 → BS5 email apply). That is a working loop with no job-board risk. Then add the Dice / Indeed / LinkedIn adapters and the Chrome extension.

**Data sources**

| Source | How requirements come in | Notes |
|---|---|---|
| Vendor requirement emails | Shared Gmail / Outlook inbox via API | Usually the largest, cleanest C2C source; build first |
| Dice | Jobs data provider or scraper actor (e.g. Apify) | Direct scraping conflicts with Dice's terms |
| Indeed | Licensed jobs API (e.g. TheirStack) or scraper actor | Same as above |
| LinkedIn | Licensed jobs data provider only | LinkedIn enforces its no-scraping terms strictly |
| Other boards | One new adapter each | Add as the domain expert names them |
| Manual paste | Already built in C2 | Fallback |

---

### BS0 — Consultant Bench Fields

**Goal:** the candidates database holds everything needed to market a bench consultant.

**Features**

- Bench fields on `candidates` (Section 4 additions): migration, API, edit form
- C1 parser also extracts visa type and location preferences when the resume states them
- Bench page: consultants on bench, days on bench, owner, visa, target rate, filters
- Bulk update of bench status

**Done when**

- [ ] Bench fields are editable and filterable
- [ ] Days on bench is shown and correct
- [ ] All existing C1 tests still pass

---

### BS1 — Requirement Sources

**Goal:** fresh requirements flow in from every source automatically.

**Features**

- `SourceAdapter` interface: `fetch(since) -> list[RawPosting]`, `health_check()`
- Adapters:
  1. **Email inbox** (Gmail / Outlook API): read vendor requirement emails, split emails that list several requirements, capture the vendor sender
  2. **Dice, Indeed, LinkedIn:** through a configurable provider; search with keyword sets built from the bench's skills (e.g. "Java AWS C2C")
  3. **Manual paste:** reuse C2
- Celery beat schedule per source (e.g. every 2 hours), with retry and backoff
- Raw postings stored with a hash so exact repeats are skipped
- Sources settings page: enable/disable, provider, keys, schedule, last run, errors

**Done when**

- [ ] The email adapter imports a test inbox and splits multi-requirement emails (passes on the 24-email fixture inbox; the live inbox waits on an app password: `scripts/load_test_inbox.py`)
- [ ] At least one board adapter pulls live postings through a provider (waits on an Apify or TheirStack key)
- [x] Re-running a source creates no duplicate raw postings
- [x] A failing source shows its error and does not stop the others

---

### BS2 — C2C Requirement Finder

**Goal:** turn raw postings into clean, deduplicated C2C requirements.

**Features**

- Each raw posting becomes a `job_orders` row with `kind = external_requirement`, parsed by the C2 parser
- C2C classifier: tax terms (C2C / W2 / 1099 / unknown), visa allowed or blocked ("USC/GC only", "no H1B"), "no third party" flags, with a confidence score
- Extract vendor, vendor contact email, end client, apply method, posting URL
- Dedupe across sources: the same role from several vendors is grouped under one `dedupe_group_id`
- Freshness: expire after N days or when the posting disappears
- Requirements feed: C2C only by default; filters for skill, visa, rate, location, remote, source, posted date; grouped duplicates

**Done when**

- [x] On 50 labelled postings, C2C classification is at least 90% correct (98% on the first run, 100% after tuning; `tests/fixtures/requirements`; a sample of the agency's real inbox is the next check)
- [x] Visa restrictions are captured correctly on a labelled test set (allowed and refused lists both exact on 50 of 50)
- [x] The same role posted by 3 vendors shows as 1 group (4 roles × 3 vendors, 6 near misses, no wrong merges)
- [x] "W2 only" and "no C2C" roles are hidden from the C2C feed

---

### BS3 — Bench Matching + Daily Hotlist

**Goal:** every requirement gets its best bench consultants, and every consultant gets their best requirements.

**Features**

- Requirement → consultants: reuse C3, limited to `is_bench` consultants who are `on_bench` or `marketing`
- Consultant → requirements: reverse ranking using the same filters, search and Claude rerank
- Extra hard filters: visa allowed, tax terms, rate range, relocation / remote, requirement not expired
- Daily hotlist per consultant (e.g. top 15 new requirements); recruiter view of their consultants
- Runs on every new requirement and every morning for the whole bench

**Done when**

- [x] A consultant never sees a role their visa or tax terms block (tested in both directions: hotlists and requirement matching, `tests/modules/hotlists/test_bench_filters.py`; rule 18 is a filter too)
- [x] Hotlists for 50 consultants generate in under 2 minutes (8.3 s for 50 consultants × 1,000 open requirements with a 0.2 s fake AI per batch; about 70 s projected at real Claude latency, measured once credits are in)
- [x] Recruiter top-5 picks appear in the system's top 10 at least 70% of the time on the test set (C3's reviewed set through the bench path: 50/50, ranked by rules; the AI-ranked run waits on credits)

---

### BS4 — Prepare & Verify Panel

**Goal:** a consultant's profile is ready and checked for one requirement in a single panel. This is the "modifications / verification" step.

**Features**

- Opens as a side panel when the recruiter clicks **Apply** on a match (BS5)
- **Tailored resume:**
  - Rewrite the summary for the requirement
  - Reorder skills and projects so the must-haves come first
  - Align wording to the job description only where the experience already exists
  - Side-by-side diff against the base resume; every change traces to the source resume
  - Blocks any added skill, employer, date, certification or project
  - Export DOCX and PDF with the agency template
- **Verification checklist** (automatic, each pass/fail with a reason):
  - Visa allowed for this role
  - C2C / tax terms allowed
  - Rate within the consultant's and the role's range
  - Location / relocation / remote fits
  - Not already submitted to this end client through any vendor in the last X days
  - Resume updated within X days
  - Consultant consent and right to represent (RTR) confirmed
  - Must-have skills covered (C3 chips)
- A failed check blocks Apply unless the recruiter overrides it with a reason (logged)

**Done when**

- [x] 20 tailored resumes checked against source: zero invented items (an adversarial model on 20 fixture resumes, checked by an independent checker: 100 honest rewordings kept, 135 additions blocked; real Claude: `make eval-tailoring`, waits on credits)
- [x] The duplicate end-client check blocks a repeat submission (tested)
- [x] Every override is logged with user and reason

---

### BS5 — Apply Button

**Goal:** one click in the Matches tab applies the consultant on the requirement's source.

**Matches tab on a Bench requirement**

```
┌──────────────────────────────────────────────────────────────────────────┐
│ Java Developer — C2C                                                      │
│ [Dice] Posted 2h ago · Remote · C2C allowed · H1B OK · $65–70/hr          │
│ Vendor: ABC Tech · End client: Bank of X      [View original posting ↗]   │
├──────────────────────────────────────────────────────────────────────────┤
│ Ranked 8 │ Shortlisted 2 │ Applied 3 │ Rejected 1                         │
├──────────────────────────────────────────────────────────────────────────┤
│ 84  Ravi K.  [H1B · on bench 12 days]                    [☆ Shortlist ]   │
│     Java Developer · Dallas, TX · 8 yrs                  [  Apply ↗   ]   │
│     ✓ Java  ✓ Spring  ✓ AWS  ✗ Kafka                        Not a fit     │
└──────────────────────────────────────────────────────────────────────────┘
```

- Actions on Bench requirements: **Shortlist · Apply · Not a fit**. **Apply** replaces **Contact now**; client job orders keep **Contact now**.
- New **Applied** tab next to Ranked, Shortlisted, Rejected.
- Header shows source badge, posted time, tax terms, visa rule, rate, vendor, end client and **View original posting ↗**.

**What Apply does**

1. Opens the BS4 prepare panel (tailored resume diff + checklist)
2. Then by apply method:

| Apply method | Button | What happens | Human step |
|---|---|---|---|
| Portal (Dice, Indeed, company site) | **Apply on Dice ↗** | Opens the original posting in a new tab and downloads the tailored resume; later, the Chrome extension fills the form and attaches it | Recruiter clicks the site's Submit |
| LinkedIn | **Apply on LinkedIn ↗** | Opens the posting with the tailored resume downloaded and answers ready to paste | Recruiter applies manually |
| Vendor email | **Email vendor** | Opens a ready email to the vendor contact with resume, rate, availability and RTR note, sent from the recruiter's mailbox | Recruiter clicks Send |

3. Back in the portal: **"Applied?" → Yes** moves the card to the Applied tab and writes a `submissions` row + activity

**Step 2 — Chrome extension (after the email and redirect paths work)**

- Manifest V3, signs in with the portal account
- Detects the posting, pulls the prepared submission from our API, fills known fields, attaches the resume
- Never clicks Submit; marks the submission applied after the recruiter submits

**Done when**

- [x] Apply opens the correct source URL and downloads the tailored resume (the posting opens and BS4's approved tailored resume downloads, else the consultant's own; `test_apply_sends_the_approved_tailored_resume`)
- [ ] Email apply sends from the recruiter's mailbox and logs the submission (tested end to end against a fake mail server; a live send waits on a mailbox app password)
- [x] "Applied?" confirmation moves the card to Applied and logs it (on the requirement page's Submissions card; BS3's matches list reuses the same Apply sheet)
- [x] Applying twice to the same end client is blocked (across vendors, on every path that sends; API and browser tests)
- [x] (Extension) fills and attaches on Dice and one careers site in testing; no auto-submit path exists (Dice and Greenhouse fixture pages; a static scan and a runtime check for submits; live sites by hand)

---

### BS6 — Submission Tracker + Bench Dashboard

**Goal:** managers see where every consultant stands and how productive the team is.

**Features**

- Submissions board: ready → applied → vendor acknowledged → interview → placed / rejected
- Follow-up reminder when a vendor hasn't replied in 48 hours
- Vendor stats: response rate, interviews per vendor
- Bench dashboard:
  - Consultants on bench, days on bench (no bench cost: left out on purpose)
  - Submissions per consultant per day and per recruiter per day
  - Requirements found per source per day, C2C share
  - Submission → interview → placement rates
  - Consultants with zero submissions in 3 days (alert)
- CSV export, weekly email to owners

**Done when**

- [x] Numbers match a manual count on seeded data (`tests/modules/submissions/test_dashboard.py`, counted by hand; a second agency and a placed consultant are kept out)
- [x] Dashboard loads in under 2 seconds (0.11 s for 200 consultants, 2,000 requirements and 3,000 submissions)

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

> **Reuses:** BS5's email sending from the recruiter's mailbox and templates.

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

- [x] A recruiter can contact 20 candidates in one click (`test_twenty_candidates_are_contacted_in_one_click`; in the browser, `tests/e2e/outreach.spec.ts` reviews the plan and sends it with one click)
- [ ] Replies appear in under 1 minute and are classified correctly on a test set (a reply is stored and threaded when the webhook arrives, labelled seconds later, and the Inbox refreshes every 10 s; the fallback phrase rules label at least 70% of the 64 labelled replies; the AI's 90% target is `make eval-replies`, which waits on credits)
- [x] STOP immediately blocks all future SMS to that number (tested: `test_stop_blocks_every_later_text_to_that_number`, plus a STOP during a send, after an AI opt-out a recruiter corrects, and to the agency's old number)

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

- [x] A candidate can finish a screen on mobile in under 5 minutes (`tests/e2e/prescreen.spec.ts`: a 390 px phone, quick replies, done in well under 5 minutes, no sideways scroll)
- [x] Summary and score appear on the job page when the screen completes (the match card in the Matches tab, with the transcript; `test_an_interested_reply_gets_the_link_and_the_finished_screen_reaches_the_job`)
- [x] Knockout rules work on test cases (`tests/modules/prescreen/test_rules.py`, and by chat in `test_flow.py`)

---

### C6 — Submittal Pack + Approval Queue

**Goal:** a client-ready submittal in one click.

> **Reuses:** BS4's resume tailoring, template export and duplicate end-client guard; BS6's `submissions` tracking.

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

- [x] Submittal pack generates in under 30 seconds (`test_one_click_builds_a_client_ready_pack_in_under_30_seconds` times the request; `make eval-submittal` times each real-Claude pack)
- [x] No hallucinated experience (checked against source resume on 20 tests): `tests/modules/submittals/test_truthfulness.py`, an adversarial fake model on BS4's 20 fixture resumes, checked by an independent checker; `make eval-submittal` runs the same 20 with real Claude
- [x] Approve → email sent → activity logged → status updated (`test_approve_emails_the_client_logs_it_and_marks_it_sent`)

---

### C7 — KPI Dashboard + Analytics

**Goal:** owners see exactly where time and money go.

> **Reuses:** BS6's dashboard layout and metric queries.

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

> **Reuses:** BS1's adapter pattern and scheduler; job-board adapters already exist from BS1.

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
12. Bench module: tailored resumes may reword, reorder and emphasize only. Never add skills,
    employers, dates, certifications or projects. Every change must trace to the base resume.
13. Nothing submits on a third-party site without a human click. The extension never auto-submits.
14. Each external source is an adapter in modules/sources/adapters/ behind SourceAdapter.
15. Visa and tax terms are hard filters in matching; never rank a blocked consultant.
16. Block duplicate submissions per consultant + end client across all vendors.

## Commands
- make dev      # start all services
- make test     # run backend + frontend tests
- make migrate  # apply migrations
- make seed     # load demo data

## Current focus
Component: <BS0 | BS1 | ... | C4 | ...>  (update this line each session)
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

**For Bench Sales Module components, use:**

```
Read CLAUDE.md and docs/PROJECT_PLAN.md (Section 5.1 Bench Sales Module).
C0–C3 are built. We are building component <BS#> — <name> only. Do not start other components.

1. Summarize the goal and list the files you will create or change, including
   which existing C1/C2/C3 code you will reuse.
2. Propose data model changes and API endpoints. Wait for my OK.
3. Build backend first (models, migration, service, router, tasks, tests).
4. Then the frontend (and extension code for BS5 step 2).
5. Run all tests and fix failures; existing tests must stay green.
6. Walk through the "Done when" checklist with proof for each item.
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
| **M1 — Internal demo** ✅ | C0–C3 | Upload candidates, paste a JD, see ranked matches |
| **M1.5 — Bench pilot** | BS0–BS6 | C2C requirements pulled in, consultants matched, prepared, applied from the portal; bench team uses it daily |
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

**Bench pilot (M1.5) — measure before and after**

| Metric | Baseline (ask the bench team) | Target after 30 days |
|---|---|---|
| Requirements reviewed per recruiter per day | ___ | 3x |
| Submissions per recruiter per day | ___ | +50% |
| Time from requirement posted to submission | ___ hours | under 2 hours |
| Average days on bench | ___ | −25% |
| Submissions rejected for eligibility or duplicates | ___ | near zero |
