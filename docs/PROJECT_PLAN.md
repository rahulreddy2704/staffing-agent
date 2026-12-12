# StaffPilot — AI Bench Sales Engine for Staffing Agencies

Status update 2026-12-12: see Build Status; sections below are dated history unless marked.

> Working name. Replace "StaffPilot" everywhere once you choose a brand.
>
> **Status (2026-10-09):** C0–C3, the Bench Sales Module BS0–BS6, C4, C5, C6 and BS7 (the Recruitment switch and the `bench_sales` role, ADR 017) are built. Still waiting on credentials: the live inbox and job-board checks (BS1), a live mailbox send (BS5), a live Twilio number and SendGrid inbound route (C4), and the real-Claude evals (C1–C3, BS3, BS4, C4, C5, C6). **Lead product:** the bench pilot is built (C0–C3 foundation, BS0–BS7). Recruitment C7–C13 is secondary and waits until the bench pilot is settled (Section 5).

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

## Cypress verification addition 2026-10-26

User requested Cypress tests adapted from the Cypress Real World App patterns. Add Cypress
as one web development dependency alongside Playwright. Acceptance: run independent browser
checks for signed-out redirects, signup/dashboard/logout/login, invalid credentials,
Recruitment switching and CSV import into the bench against the local development stack.
Use unique synthetic agencies and candidates; these records persist locally. No database
reset, provider sends, product changes, API changes or schema changes are in scope.
Verify with the Cypress run, web check and existing browser tests; record exact outcomes,
update Build Status and regenerate Repomix. This explicitly permits the requested test
dependency as an exception to the earlier completion audit's no-new-dependencies constraint.

Verification: Cypress Chrome 156 passed all 5 tests; existing Playwright run passed 22
and failed 17 of 39 tests. Web typecheck/lint passed. Failures and environment limits are
recorded in [browser test results](browser-test-results-2026-10-26.md); this is not a release
approval. Microsoft Playwright's reference repository was also downloaded at the user's request.

## Browser and dependency remediation 2026-10-26

User authorized fixing all issues noticed during browser verification: the 17 Playwright
failures, initial Cypress failures and 11 dependency advisory nodes. Supersedes the prior
verification-only restriction only for demonstrated fixes. Reproduce serially, inspect
local console-provider/worker configuration, then fix the narrow responsible layer.
Preserve existing user changes, assertions, tenancy and provider safety. No exception
suppression, skipped tests, blanket dependency overrides or production sends.

Acceptance: all 39 existing Playwright tests and five Cypress Chrome checks pass in
sequential runs; resolve dependency advisories using compatible patches or justified
dependency reductions. Run web checks/build, relevant backend regressions, backend lint
and extension gates; report unavailable prerequisites honestly. Independent code,
correctness, scope and verification review, updated evidence/Build Status and Repomix
are required. Record any remaining external blocker rather than claiming completion.

Remediation evidence: Playwright 39/39, Cypress Chrome 5/5 and Electron 5/5, backend combined coverage 1589 passing cases (0 skipped), extension 14/14. Backend evidence combines unchanged initial passes with remaining/affected cases after the calendar OAuth clock fix; every current collection node is covered. Web check/build, backend Ruff and npm audit (zero vulnerabilities) passed. Detailed causes and evidence: [browser results](browser-test-results-2026-10-26.md).

## Hyperswitch sandbox verification addition 2026-10-27

User authorized Hyperswitch for payment testing only. Keep Stripe subscription billing,
seat pricing, portal and webhooks unchanged. Add `scripts/hyperswitch_smoke.py` using
installed httpx with a fixed hosted sandbox origin, explicit FauxPay dummy routing,
synthetic cards and a fixed USD 1.00 test amount. No application integration, database
writes, dependencies, production configuration or self-hosted services are needed.

Acceptance: opt-in checks confirm a successful payment, a genuine card decline and a
full refund; reject authentication/configuration errors and pending/malformed outcomes.
Disable redirects, bound requests, and never print keys, card data or raw responses.
`HYPERSWITCH_SANDBOX_API_KEY` and `HYPERSWITCH_SANDBOX_PROFILE_ID` are script-only inputs
needed to authenticate and select the dedicated sandbox business profile. Document
setup and distinguish offline checks from live provider evidence and Stripe validation.

Verification from the repository root:
`apps/api/.venv/Scripts/python.exe -m pytest -q scripts/tests/test_hyperswitch_smoke.py`;
`apps/api/.venv/Scripts/python.exe -m ruff check --config apps/api/pyproject.toml scripts/hyperswitch_smoke.py scripts/tests`;
`apps/api/.venv/Scripts/python.exe -m ruff format --check --config apps/api/pyproject.toml scripts/hyperswitch_smoke.py scripts/tests`;
then opt-in `apps/api/.venv/Scripts/python.exe scripts/hyperswitch_smoke.py` when sandbox
credentials exist. Full application/browser/extension gates are not required for this
isolated script because no application code changes; retain existing release gates.
Record missing live prerequisites, obtain independent review, update Build Status and
regenerate Repomix. Rollback removes the standalone check; synthetic sandbox records may
persist, and existing application billing/data must remain untouched.

Evidence (2026-10-27): 29 offline cases passed; project-configured Ruff lint and format
checks passed for both new Python files. Missing-credential execution stopped before
network access. Live Hyperswitch verification remains blocked by absent sandbox API key
and profile ID. This does not verify Stripe subscriptions or change C12 release status.

## 1. What We Are Building

An AI system that turns a staffing agency's **bench of consultants into submitted, applied-to C2C requirements**, with as little manual work as possible. This is the product's winning point and what we sell and pilot first.

**Pitch (lead product: Bench Sales Module)**

1. Our API pulls live C2C requirements from vendor emails and job sites.
2. Each requirement is matched to the bench consultants it fits, with visa and tax terms as hard filters.
3. The bench sales person sees all of them in one place and contacts the vendor when there is a proper match.

*Status:* the pull, match and apply code is built. The live pull (vendor inbox, Dice/Indeed/LinkedIn keys) and the live vendor send (recruiter mailbox) are still waiting on credentials (BS1, BS5), so say "live" only once those checks pass.

**Four guarantees (the trust pitch; each is enforced by the test linked)**

1. **Visa and tax terms are hard filters.** A consultant never sees a role their work authorization or tax terms block. [Test](../apps/api/tests/modules/hotlists/test_bench_filters.py): `test_a_consultant_never_sees_a_role_their_visa_or_tax_terms_block`
2. **One send per consultant per end client,** across every vendor, checked at apply, at send and again just before an email goes out. [Test](../apps/api/tests/modules/submissions/test_apply.py): `test_the_same_end_client_through_another_vendor_is_blocked`
3. **Nothing goes out without a person clicking send.** Preparing a submission sends nothing. [Test](../apps/api/tests/modules/submissions/test_trust.py): `test_nothing_is_sent_until_someone_clicks_send`
4. **Every send is on the record.** Each submission's trust trail shows its source, verification result, duplicate check and who clicked send, read from the audit log. [Test](../apps/api/tests/modules/submissions/test_trust.py): `test_the_trail_shows_source_verification_duplicate_check_and_who_sent_it`

The same four appear on the sign-in page (`apps/web/components/auth/guarantees.tsx`). Change them in both places.

**Core flow (lead product: Bench Sales Module)**

```
C2C requirements found (job boards, vendor emails) → Find & classify C2C requirements
→ Match bench consultants (visa, tax, rate and location as hard filters) → Prepare & verify
(tailored resume + checks) → "Apply" button → source site or vendor email → Track submissions
→ Bench dashboard
```

**Gaps this solves:** bench consultants sit unmarketed for days, requirements are found and matched by hand, resumes are edited one by one, the same consultant gets sent to the same end client twice, and nobody measures the result.

**North-star metrics (bench team)**

- Requirements reviewed per recruiter per day
- Submissions per recruiter per day
- Time from requirement posted to submission (goal: under 2 hours)
- Average days on bench
- Submissions rejected for eligibility or duplicates (goal: near zero)

**Secondary product: Recruitment (client job orders).** Built in C0–C7 and parked. It shares the codebase and the database, and it is off by default per agency (`recruitment_enabled`, ADR 017). It is not the lead, not the demo and not the first pitch. Its flow is job order → match → outreach → pre-screen → submittal → schedule → follow-up → analytics, and it comes back only after the bench pilot is settled.

**Product rules**

1. **Human in the loop:** nothing goes to a client without a recruiter's approval.
2. **Multi-tenant from day one:** every row belongs to an `agency_id`.
3. **Everything is an event:** every action writes to the `activities` table, which powers analytics.
4. **Configurable, not hardcoded:** screening questions, templates and rules live in per-agency settings.
5. **Integrations use the adapter pattern:** the core never talks to Bullhorn, Ceipal or others directly.
Pilot: no SSN/DOB/passport/bank/visa-document storage. Volume-level encryption covers the remaining PII. Field-level encryption is required before any of these fields are added.

### Lead feature: Bench Sales Module (build first)

The **Bench Sales Module** is the product. It serves the bench sales team: the agency's own consultants → C2C requirements found on US job sites and vendor emails → apply.

```
Dice / Indeed / LinkedIn / vendor emails → Find C2C requirements → Match bench consultants
→ Prepare & verify (tailored resume + checks) → "Apply" button → source site → Track submissions
```

- **Same codebase as Recruitment:** same `candidates` and `job_orders` tables (requirements are job orders of kind `external_requirement`). Recruitment is switched off for new agencies by default.
- **Built right after C3, before C4** (Section 5.1). The Recruitment components C4–C13 come later and reuse the module's pieces.

**Bench module rules**

6. **Truthful profiles only:** tailoring may reword, reorder and emphasize; it never adds skills, employers, dates, certifications or projects.
7. **A human clicks the final submit:** the portal prepares everything and opens the source page; no bot submits on a third-party site.
8. **Sources are adapters:** each site is one adapter behind `SourceAdapter`, so a scraper can be swapped for a licensed API without touching the rest.
9. **Visa and tax terms are hard filters:** a consultant is never matched to a role their visa or tax terms don't allow.
10. **No duplicate submissions:** the same consultant is never sent to the same end client twice, through any vendor.

*Note: rule numbers in this section are local. The enforced numbering is CLAUDE.md rules 1-18 (human submit = CLAUDE.md rule 15).*

---

## 2. Tech Stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | Next.js 16.4.3 (App Router) + TypeScript + Tailwind + shadcn/ui | Fast UI, good defaults |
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
| Testing | pytest, Playwright, Cypress | API and end-to-end tests; Cypress added 2026-10-26 (see its section above) |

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
| C0 | Foundation (repo, Docker, auth, multi-tenancy, activity log) | Shared | 3–4 days | ✅ Built |
| C1 | Candidate database + resume parsing | Shared | 4–5 days | ✅ Built |
| C2 | Job order intake + parsing | Shared | 3 days | ✅ Built |
| C3 | Matching engine | Shared | 4–5 days | ✅ Built |
| **BS0** | **Bench:** consultant bench fields | Bench | 1–2 days | ✅ Built |
| **BS1** | **Bench:** requirement sources (email inbox + job boards) | Bench | 5–7 days | ✅ Built (live checks pending) |
| **BS2** | **Bench:** C2C requirement finder | Bench | 4–5 days | ✅ Built |
| **BS3** | **Bench:** bench matching + daily hotlist | Bench | 3–4 days | ✅ Built (AI-ranked checks wait on Claude credits) |
| **BS4** | **Bench:** prepare & verify panel | Bench | 4–5 days | ✅ Built (the real-Claude tailoring check waits on credits) |
| **BS5** | **Bench:** Apply button (+ Chrome extension) | Bench | 5–7 days | ✅ Built (live mailbox send and live Dice check pending) |
| **BS6** | **Bench:** submission tracker + bench dashboard | Bench | 3–4 days | ✅ Built (no bench cost, by the user's decision) |
| **BS7** | **Bench:** Recruitment switch + bench_sales role (ADR 017) | Bench | 1 day | ✅ Built |
| C4 | Candidate outreach (SMS + email) | Recruitment | 4 days | ✅ Built (live Twilio check and the AI reply eval pending) |
| C5 | AI pre-screen | Recruitment | 4–5 days | ✅ Built (the real-Claude check of skill questions and follow-ups pending) |
| C6 | Submittal pack + approval queue | Recruitment | 4 days | ✅ Built (the real-Claude write-up check pending) |
| C7 | KPI dashboard + analytics | Recruitment | 3 days | ✅ Built |
| C8 | Interview scheduling | Recruitment v2 | 3–4 days | ✅ Built (booking/calendar browser and live calendar checks pending, per completion audit 2026-10-21) |
| C9 | Follow-up nudges (submit → start) | Recruitment v2 | 3 days | ✅ Built |
| C10 | Candidate database reactivation | Recruitment v2 | 2–3 days | ◐ Partial: campaign send, response links and audited updates built; inbox reply attribution incomplete (completion audit 2026-10-21) |
| C11 | ATS integrations (Bullhorn first) | Recruitment v2 | 5–7 days | ✅ Built (live transports and provider checks external/incomplete) |
| C12 | Agency settings, onboarding, billing | Recruitment v2 | 4 days | ✅ Built (live Stripe verification pending) |
| C13 | Hardening: security, audit, monitoring | Recruitment v2 | 3–4 days | ✅ Built (code); release evidence incomplete; business/legal review external |

**Build order:** C0–C3 ✅ → **BS0–BS7 (Bench Sales Module, the lead product, built)** → Recruitment C4–C13 (secondary; resume only after the bench pilot is settled).

**Bench pilot = C0–C3 + BS0–BS6 (+ BS7 switch).** This is the product to sell and pilot. Recruitment (C4–C7) is a secondary module for later and is off by default; it is not needed for the bench pilot.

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

## 5.2 Bench Sourcing Quality (BS8–BS11)

**Migration numbers reassigned 2026-12-12 in build order; 0034 is BS8 (built).** Map: BS8 0034 (built); BS9b 0035; BS10 0036; RU1 0037; RU3 0038; RU2 0039; RU5 0040. RU4 adds no migration, so it has no number; 0041 is unused. BS8b, BS9a, BS11, RU0 and RU6 add no migration.

Goal of the section: the product is the filter, not the scraping. Fetch narrowly, gate
before saving, show only requirements the bench can win, and measure precision and cost per
source. Rules first, AI only after the gate. Existing requirements, submissions, hotlists and
the 14-day feed setting keep working. Rollout is observe, then enforce per agency.

### BS8 — Gate before saving (observe mode)

**Goal:** postings the bench cannot win never become requirements or AI parses. Nothing is
blocked until an agency turns enforce on.

**Features**

- Gate stage in `ingest_one()`, before `create_requirement()`. Rules only. Steps in order,
  each recording a reason code: `stale` (older than `max_age_hours`), `not_us`,
  `c2c_missing` / `terms_blocked` (classifier), `duplicate` (attach vendor to the existing
  requirement group, create nothing), `no_bench_fit` (no on_bench or marketing consultant
  passes `fit.evaluate()` and reaches the skill-overlap minimum), `empty_bench` (held).
- Fingerprint: normalized title + rules-extracted end client (when present) + city/state +
  sorted extracted skills. The post-parse dedupe in `requirements/dedupe.py` is unchanged.
- `observe` mode: every decision is recorded with its reason. Nothing is blocked; ingest
  proceeds exactly as today.
- `enforce` mode (per agency): rejected postings get no requirement and no AI parse.
  Raw text is cleared at rejection, except `no_bench_fit` and `empty_bench`, which keep text
  for 72 h for BS8b.
- Purge (beat, hourly): clears text past its 72 h hold, deletes `gate_decisions` past
  `GATE_REJECT_TTL_DAYS`, deletes stored attachments for cleared rows, and writes one
  activity row per agency per run.
- `GET /sources/summary` gains a per-source reason breakdown. This is how observe data is
  reviewed before enforce is turned on.
- Counters per source per day into `source_daily_stats`.

**Reuses:** `requirements/ingest.py` (`ingest_one`, `_pending`), `requirements/classifier.py`,
`requirements/extract.py`, `requirements/dedupe.py` (unchanged), `matching/skills.py`,
`matching/fit.py`, `matching/terms.py`, `matching/bench.py`, `sources/models.py` (`RawPosting`),
`sources/service.py` (`pull_summary`), `ai/models.py` (`ai_calls`, for the test assertion).

**Data model (migration 0034, additive)**

- `gate_decisions`: `id`, `agency_id` (RLS, `TenantScoped`), `source_id` (`same_agency_fk`),
  `raw_posting_id` (bare UUID, as in `jobs.raw_posting_id`), `fingerprint` varchar(64),
  `reason` varchar(40), `status` (`observed` | `rejected` | `held`), `mode`, `decided_at`,
  `expires_at`. Index on `(agency_id, expires_at)`.
- `source_daily_stats`: `agency_id`, `source_id`, `day`, `evaluated`, `passed`,
  `rejected` jsonb (reason → count), `est_cost_micros` bigint default 0, `soft_warned_at`,
  `hard_stopped_at`. `UNIQUE (agency_id, source_id, day)`.
- Text clearing is a per-row ORM update on `raw_postings` (no bulk update, rule 1). `body`
  is set to `''` because it is NOT NULL. `title`, `company`, `location_text`, `url`,
  `sender_*`, `raw` are set to NULL or `{}`. The row itself stays as a text-free dedupe key.
- `job_orders.gate_fingerprint` varchar(64), null: the duplicate key (title, end client, city/state, sorted skills), indexed with `agency_id`.
- `raw_postings.text_cleared_at` timestamptz, null: set when the gate clears a posting's text.
- `UNIQUE (agency_id, id)` on `sources` already exists (`uq_sources_agency_id_id`); nothing to add.

**Settings**

- `agencies.settings["bench_gate"]` (pydantic, `modules/requirements/gate_settings.py`):
  `mode` (default `observe`), `max_age_hours` (72), `skill_overlap_pct` (50),
  `hold_on_empty_bench` (true).
  Read and changed by owners and admins through `GET` and `PATCH /requirements/gate/settings`.
- Env: `GATE_REJECT_TTL_DAYS=7` (`core/config.py` and `.env.example`).

**Done when** (status: built and in observe mode; the 14-day observe review before enforce is open)

- [x] 1,000-posting fixture (C2C, W2-only, stale, duplicates, no fit, empty bench) in
      enforce mode creates requirements only for the expected subset
- [x] Zero `ai_calls` rows for rejected postings (asserted on the audit table)
- [x] Rejected raw rows hold no posting text (except `no_bench_fit` / `empty_bench` within 72 h)
- [x] Purge clears text at 72 h, deletes gate rows at TTL, deletes attachments, logs activity
- [x] Observe mode records decisions and ingests every posting as today; existing
      `tests/modules/requirements/test_ingest.py` passes unchanged, including the
      failing-batch test
- [x] Enforce is switchable per agency, covered by tests for both modes
- [x] Source health strip shows the per-reason breakdown
- [ ] `make test` passes; `docs/architecture.md` and `docs/data-model.md` updated
- [ ] Before enforce is turned on for any agency: 14 days of observe data reviewed per source

### BS8b — Re-check and empty-bench holds

**Goal:** postings held or rejected for bench fit are re-gated when the bench changes, while
their text is still kept.

**Features**

- When a consultant joins the bench or changes skills, enqueue (`run_after_commit`) a re-gate
  of postings with `held` or `no_bench_fit` status and `expires_at` still in the future.
- A posting that now passes becomes a requirement and is removed from the hold.
- Banner on the feed and the source health strip while the bench is empty.
- Limit, documented: there is no re-fetch. Text is gone after 72 h, and by then the posting
  is stale under the same gate anyway.

**Reuses:** `modules/bench/membership.py` and the bench service (hook point, to verify in the
session), `requirements/tasks.py` (`ingest_postings`), `requirements/feed.py`.

**Data model:** none beyond BS8 (`gate_decisions.status`).

**Settings:** none beyond `bench_gate`.

**Done when**

- [x] A consultant added inside the 72 h window turns a held posting into a requirement (test)
- [x] Outside the window the posting stays rejected and holds no text (test)
- [x] The empty-bench banner shows and clears (test)

### BS9a — Bench-driven query builder, spend ledger, budgets

**Goal:** fetch only what active consultants can fill, and stop at budget.

**Features**

- Query builder from active consultants (skill clusters, accepted visas, minimum rate),
  merged, capped at `queries_per_source_day` per source. Manual queries remain for owner/admin.
- Only-new fetching: provider cursors (`sources.cursor`) and the existing unique keys on
  `raw_postings`. Adapters without a cursor are listed in the session and documented.
- Budget per source per agency per day: postings fetched and estimated provider cost.
  Warn once at 80%, stop at 100%, following the `billing/usage.py` pattern (check before,
  record after, `soft_warned_at`, owner email via a Celery task, activity row).
- Cost is a per-adapter estimate constant in `sources/adapters/`, labelled as an estimate,
  not an invoice.
- Activity rows for budget stops and changes to budgets or query caps.

**Reuses:** `sources/keywords.py`, `sources/runner.py`, `sources/service.py`,
`sources/tasks.py`, `sources/adapters/base.py` (`SourceAdapter`),
`billing/usage.py` and `billing/tasks.py` (pattern, copied not imported),
`matching/bench.py` (the consultant set).

**Data model:** `source_daily_stats` (created in 0034). No new table.

**Settings**

- `agencies.settings["source_budget"]` (pydantic, `modules/sources/budget_settings.py`):
  `queries_per_source_day` (25), `postings_per_source_day` (500),
  `est_cost_usd_per_source_day` (5.00). Starting values, to be tuned from observe data.

**Done when**

- [ ] For 40 bench consultants the builder produces at most 25 queries per source
- [ ] A budget stop halts fetching for the source and alerts owners once (80% warns once)
- [ ] A second run fetches no posting ids it has already seen (test)
- [ ] Recruiter role cannot create manual queries (test)
- [ ] Activity rows written for stops and setting changes

### BS9b — TheirStack webhook (only if the plan includes webhooks)

**Goal:** new jobs arrive by push, through the same filters.

**Features**

- Public endpoint `POST /webhooks/theirstack/{path_secret}`, added to `PUBLIC_ENDPOINTS`
  (rule 13). It checks the path secret and HMAC signature, and the tenant is found through
  `cross_tenant_lookup()` (rule 1).
- Filters identical to the BS9a query builder. Polling stays as fallback.
- Behind `sources.theirstack_webhook_enabled`.
- Live check: Not run until a key and confirmed plan terms exist.
- If the plan has no webhooks, this component is dropped and polling with cursors stays.

**Reuses:** `sources/adapters/theirstack.py`, `outreach/router.py` (path-secret pattern),
`jobs/router.py` (inbound webhook pattern), the BS8 gate.

**Data model:** migration 0035, additive: `create_lookup_function()` for source → agency.

**Settings:** env `THEIRSTACK_WEBHOOK_SECRET` (`.env.example`); agency setting above.

**Done when**

- [ ] Bad signature or path secret → 401 and no row written (test)
- [ ] Good signature with matching filters → postings go through the gate (test)
- [ ] Live check listed as Not run

### BS10 — Source tiers, alert ingest address, Apify allowlist

**Goal:** safe channels first. Dice runs only where it is allowed.

**Features**

- Tier shown in Settings (derived in code, no migration): 1 first-party (inbox, alert
  address, paste); 2 licensed provider; 3 public site (`public_site` adapter); 4 official
  partner (placeholder).
- Per-agency alert ingest address, separate from the team mailbox. It uses the forwarding
  token pattern and SendGrid inbound webhook, but routes into `raw_postings` through the
  gate. It parses what the email contains (`sources/splitting.py`, `sources/vendor_email.py`).
  Links to LinkedIn, Dice and Indeed are kept as text for the human and never fetched.
- Apify Dice: `adapters/dice.py` refuses to run for any agency not in
  `APIFY_DICE_ALLOWED_AGENCY_IDS`. A refusal is logged as activity. Devfi is added explicitly.

**Reuses:** `jobs/service.py` (token and address, lines ~403–422), `jobs/router.py`
(inbound parse, ~line 139), `sources/adapters/email_inbox.py`, `splitting.py`,
`vendor_email.py`, `dice.py`, `integrations/job_data.py`.

**Data model:** migration 0036, additive: `agencies.alert_email_token` (unique, backfilled
like `inbound_email_token`).

**Settings:** env `APIFY_DICE_ALLOWED_AGENCY_IDS` (comma-separated UUIDs; operator-set only,
`.env.example`).

**Done when**

- [ ] A forwarded Dice alert email creates gated postings with no HTTP call to dice.com
      (network guard in the test)
- [ ] Apify Dice refuses a non-allowlisted agency (test)
- [ ] LinkedIn, Dice and Indeed links in alert emails are not fetched (test)
- [ ] Tiers are shown in Settings
- [ ] ADR 029 written

### BS11 — Feed quality and measurement

**Goal:** the feed shows bench-winnable requirements, and each source proves its value.

**Features**

- Feed default: `agencies.settings["feed"]["matched_only"]`. Absent (existing agencies) means
  off, so current behaviour is unchanged. Signup writes `true`. The `show_all=1` URL param is
  a search-only view and is not saved per user.
- Funnel per source and per agency: fetched (`source_daily_stats.fetched`) → passed
  (`passed`) → matched → shortlisted → applied. The last three are derived queries.
- Metrics, pure functions in `modules/sources/metrics.py`: feed precision =
  (shortlisted or applied) ÷ shown; cost per acted-on = est. cost ÷ acted-on; weekly yield =
  acted-on per source per week.
- Vendor quality score (ADR 031) used only to sort the feed, never to hide rows.
- Source review list: a source below the yield threshold for 4 consecutive weeks is flagged
  for an admin. The flag is stored in `sources.config["review_flag"]`. Nothing is turned off
  automatically.

**Reuses:** `requirements/feed.py` (`FeedFilters`), `vendors/models.py` (`response_rate`),
`submissions/service.py` (refresh points), `bench/dashboard.py`, `sources/service.py`
(`pull_summary`), `source_daily_stats`.

**Data model:** none new. Funnel and metrics are derived. Review flag lives in JSON.

**Settings:** `feed.matched_only`, `yield_threshold` (default: fewer than 1 acted-on per week).

**Done when**

- [ ] Funnel numbers match a hand count on seeded data (test)
- [ ] Default feed hides unmatched requirements for `matched_only` agencies; `show_all` shows them
- [ ] Precision, cost per acted-on and yield are covered by tests with fixtures
- [ ] The vendor score never removes a row (test)
- [ ] The review flag is set after 4 weeks under threshold, and nothing is turned off (test)
- [ ] Activity row written when a flag is set or cleared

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

### Recruiting Upgrade (RU0–RU6)

> **Secondary module.** Everything here sits behind `recruitment_enabled` (ADR 017). Bench Sales behaviour does not change; any shared code path gets a Bench regression test.
> **Rules for the whole upgrade:** AI never sees names, contact details or protected attributes (rule 7). Every AI output is schema-validated (rule 6). Nothing is invented. No scraping of Dice, LinkedIn or Indeed; Dice only through the agency's own licensed account via an approved integration. Every new recruiting route is added to the gate inventory in `tests/modules/auth/test_recruitment_routes.py`. Each migration follows the current head (0034 at time of writing, 2026-12-12) and has RLS and activity-guard tests. Each design decision gets an ADR at the next free number (032; 021 is unused).
> **Status (2026-12-12):** RU0–RU5 are not built. RU6 is recorded as built in commits 929262f and 772f76c; this section carries no status mark, so confirm in Build Status (unverified here).
> **Build order:** RU0, RU6, RU1, RU3, RU2, RU5, RU4.
> **Decisions taken (2026-11-05):** C10 reply-attribution gap is open and is fixed first inside RU3. Ready-within-N default is 14 days, set per agency. Stale confirmations lower rank only; they never hide a candidate. RU2 loosening order: location, rate, start-by, then nice-to-haves. RU4 is blocked until the agency confirms Ceipal API access and Dice terms. Ceipal values overwrite StaffPilot values on pull, except RU3 confirmation timestamps. RU5: per-job "Not a fit" becomes a removable constraint; per-agency reasons are only suggested, never applied automatically. RU1 drops a strength with no valid resume span; gaps stay visible. Milestones (section 8) are unchanged. Eval pass thresholds are the ones already in the Makefile and eval code.

#### RU0 — Baseline
**Goal:** know today's quality and speed before changing anything.
- Run `make eval-parsing`, `eval-jobs`, `eval-matching`, `eval-replies`, `eval-submittal` with a real Claude key. Record pass/fail and date in Build Status. No key means "Not run", never "pass".
- `docs/research/recruiter-baseline.md`: timing template, per-step minutes from job received to first qualified candidate (read JD, search, shortlist, contact, pre-screen, submit), with recruiter, job and date columns. One example row marked "example".
- **Reuses:** Makefile eval targets; `tests/fixtures`; section 9 metrics.
- **Data model:** none.
- **Done when:** five eval results recorded in Build Status; template exists with the columns above.

#### RU6 — Duplicate guard fix
**Goal:** the bulk "already sent" check uses the client record, as the single-pack check already does.
- `submissions/duplicates.sent_by_candidate` and `Sent.blocks` carry client record ids. `matching/bench.py` and `hotlists/ranking.py` pass `job.client_id`.
- **Reuses:** `submissions/duplicates.py` (`find_duplicate` already uses `client_id`), `matching/bench.py`, `hotlists/ranking.py`, `submittals/service.py`.
- **Data model:** none.
- **Done when:** regression test with two client records under similar names (a consultant sent to one is still listed for the other; Build Status wording is "a similar client name", while the earlier plan wording "sharing a name" is the identical-name case, a discrepancy to check against the test file); test that the same client record under two spellings is blocked; existing Bench tests unchanged and passing.

#### RU1 — Evidence and tiers
**Goal:** every strength and gap in a match is backed by resume text, and a match shows a tier, not only a number.
- C3 rerank returns, for each strength and gap, the resume span supporting it. A span not found in the stored resume text (after whitespace and hyphenation normalisation on both sides) is dropped. A strength with no valid span is dropped. Gaps stay visible; a gap is exempt from span checks only when it states an absence.
- Tier = Strong / Possible / Stretch from must-have coverage plus AI score. No fixed numeric cutoff; the rule is written down and tested.
- Deterministic order: AI score desc, must-haves covered desc, rules score desc, vector similarity desc, candidate id.
- AI input carries no name or contact details (as today).
- **Reuses:** `matching/rerank.py` (`CandidateAssessment`, `RerankOutput`, `_claims_missing`), `scoring.py`, `fit.py`, `skills.py`, `profile.py`, `schemas.py`, `models.py`; Match web tab.
- **Data model:** `matches.evidence` (JSONB), `matches.tier` (CHECK enum). Migration 0037.
- **Done when:** on 20 job fixtures every cited span exists in the stored resume text (target 100%, false-reject rate recorded); unit tests for fabricated-span rejection, tie ordering by candidate id, tier rule table; `make eval-matching` not worse than the RU0 baseline.

#### RU3 — Freshness and Ready to submit
**Goal:** rank on how recently rate, availability and work authorization were confirmed.
- **First:** fix the open C10 gaps (reply attribution and its focused tests), after verifying the current state against `modules/reactivation/`.
- Confirmation timestamps for rate, availability and work authorization, filled from C5 pre-screen answers and C10 reactivation replies. A newer confirmation overwrites an older one; an ATS pull never writes them.
- Freshness lowers rank by a documented formula (written down, unit tested). Stale data never hides a candidate.
- Ready to submit = passed pre-screen and all three confirmed within N days. N is an agency setting, default 14.
- Read and record only: sends no messages, so opt-outs (rule 8) are untouched.
- **Reuses:** `prescreen/`, `reactivation/` (`service.py`, `public.py`), `candidates/models.py`, `matching/scoring.py`, `submittals/agency_settings.py` (setting pattern). `modules/confirmations/` is the Bench consultant check and is left alone.
- **Data model:** `candidates.rate_confirmed_at`, `availability_confirmed_at`, `work_auth_confirmed_at` (nullable timestamptz); agency setting `ready_within_days` (default 14). Migration 0038.
- **Done when:** Ready tier equals a hand count on a written seed file with expected count; C10 reply-attribution tests pass; test that an ATS pull cannot set or backdate a confirmation.

#### RU2 — Refine and Show more
**Goal:** a recruiter steers the search in plain words and sees what changed.
- "Refine" box on the job's Matches tab. Claude turns the text into a versioned search brief with fields: must, nice, exclude, domain, start-by, rate, location, work auth. The brief is a `StructuredOutput` subclass and is shown back for editing before re-rank.
- Only the listed fields are accepted. Text about a protected attribute (age, gender, race, name, photo) is refused with a message, not passed on.
- "Show more" gives the next tier. When none is left, loosen one constraint at a time in this order: location, rate, start-by, nice-to-haves. The UI and the run record name each loosened constraint. Work auth and rule 7 are never loosened; rule 17 blocked candidates are never ranked.
- Re-rank runs as a Celery task (rule 5).
- **Reuses:** `matching/pipeline.py`, `filters.py`, `retrieval.py`, `rerank.py`, `tasks.py`, `router.py`, `service.py`; `ai/llm.py` `LLMClient.structured()`; `ai/prompts/`.
- **Data model:** `search_briefs` (agency_id, job_id, version, brief JSONB, created_by, created_at); `match_runs.brief_id` (same_agency_fk). Migration 0039.
- **Done when:** refine to updated results under 10 s on the 10-job fixture set (timing recorded); every loosened constraint shown in UI and run record; tests that work auth is never loosened and a protected-attribute instruction is refused.

#### RU5 — Learn from decisions
**Goal:** "Not a fit" decisions steer later ranking, visibly.
- Per-job "Not a fit" reasons become rerank constraints shown in the brief, removable by the recruiter. Per-agency reasons are suggested to the recruiter, never applied automatically. No model training.
- `match_decisions` stores each decision with a feature snapshot (score parts, tier, coverage, freshness). The snapshot holds no name or contact details.
- **Reuses:** `matching/models.py` (`RejectionReason`, `Match.rejection_reason`, `rejection_note`, `MatchStatus`), `matching/service.py`, RU2 brief, `hotlists/` "Not a fit" pattern.
- **Data model:** `match_decisions` (agency_id, match_id, job_id, candidate_id, decision, reason, features JSONB, decided_by, decided_at; same_agency_fk; RLS). Migration 0040.
- **Done when:** a "Not a fit: missing skills" decision shows as a removable constraint and changes the next ranking; removing it restores the prior order; every decision writes one `match_decisions` row with a snapshot (test).

#### RU4 — Ceipal pull (read only)
**Goal:** bring the agency's own Ceipal candidates and jobs in.
- Live transport for `pull_candidates` and `pull_jobs` only. `push_*` stays refused and is reported off in capabilities.
- The HTTP client lives in `modules/integrations/ceipal/` (rule 4). `modules/ats/adapters/ceipal.py` calls it. Credentials are stored encrypted per agency, never in the repo (rule 11).
- Pagination, auth, rate limiting and field mapping are built here (the adapter is a stub today).
- Ceipal is source of truth. Pulled records go through C1 dedupe and merge. ATS values replace StaffPilot values except RU3 confirmation timestamps.
- Setup step: the agency confirms Ceipal API access and Dice terms in writing; the Dice terms answer is recorded in ADR 029 and the Ceipal access answer in ADR 032 (unverified: not yet written). A CSV-export fallback uses the existing import path (`candidates/imports.py`, `csv_mapping.py`).
- **Reuses:** `ats/adapters/base.py`, `ceipal.py`, `fakes.py`, `ats/sync.py`, `ats/tasks.py`, `ats/service.py`, `candidates/dedup.py`, ADR 022.
- **Data model:** none expected; confirm before building.
- **Done when:** fake-adapter test (pull, dedupe, re-run produces no duplicates; push refused); live check against a real Ceipal account marked **Not run** until credentials exist.

---

## 6. CLAUDE.md (put this in the repo root)

```markdown
# CLAUDE.md — StaffPilot

## Project
AI bench sales engine for US staffing agencies (the lead product): C2C requirement → match bench
consultant → tailor resume → verify → apply → track submissions. Secondary module, off by default
(`recruitment_enabled`, ADR 017): recruitment job order → match → outreach → pre-screen → submittal
→ schedule → follow-up → analytics. Full plan: docs/PROJECT_PLAN.md

## Stack
- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Celery + Redis, Postgres 16 + pgvector
- Frontend: Next.js 16.4.3 App Router, TypeScript, Tailwind, shadcn/ui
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
| **M1 — Shared foundation** ✅ | C0–C3 | Candidates in, a JD or requirement matched against them |
| **M2 — Bench pilot (the product)** | BS0–BS6 (+ BS7 switch) | C2C requirements pulled in, consultants matched, prepared, applied from the portal; bench team uses it daily |
| **M3 — Recruitment (secondary)** | C4–C7 | Job order → submittal flow with dashboard; off by default, only after M2 is settled |
| **M4 — Recruitment full workflow** | C8–C10 | Scheduling, follow-ups, reactivation; measure time-to-submit and starts |
| **M5 — Sellable SaaS** | C11–C13 | ATS sync, self-serve onboarding, billing, hardened for scale |

---

## 9. Pilot Success Criteria (measure before and after)

**Bench pilot (M2, the lead product) — measure before and after**

| Metric | Baseline (ask the bench team) | Target after 30 days |
|---|---|---|
| Requirements reviewed per recruiter per day | ___ | 3x |
| Submissions per recruiter per day | ___ | +50% |
| Time from requirement posted to submission | ___ hours | under 2 hours |
| Average days on bench | ___ | −25% |
| Submissions rejected for eligibility or duplicates | ___ | near zero |

**Recruitment (M3–M4, secondary) — measure only once it is switched on**

| Metric | Baseline (ask the agency) | Target after 30 days |
|---|---|---|
| Median time-to-submit | ___ hours | under 1 hour |
| Submittals per recruiter per week | ___ | +50% |
| Candidate reply rate | ___ % | +30% |
| Recruiter admin hours per week | ___ | −10 hours |
| Starts per month | ___ | +20% |
