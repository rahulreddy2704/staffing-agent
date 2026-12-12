# StaffPilot — Project Brief for AI Assistants

> Paste this whole file into ChatGPT, Gemini or any other assistant as the first message. It describes what StaffPilot is, how it is built, what is done, what is pending and how to help.
>
> Snapshot date: **Sunday 4 Oct 2026**. Repo head: `d884cf4 docs: build status after the date hydration fix`. Source of truth in the repo: `docs/PROJECT_PLAN.md`, `docs/architecture.md`, `docs/data-model.md`, `docs/decisions/001–016`, and `Build Status.docx` (progress log, the full user flow and a screen-by-screen UI map).

---

## 1. What StaffPilot is

An AI **bench sales engine for US staffing agencies**, built by Rahul Reddy Apur (Devfi). It is a multi-tenant SaaS web app (working name "StaffPilot").

**The product is the Bench Sales Module.** This is the winning point and what is sold and piloted first. The pitch: our API pulls live C2C requirements, matches them to the bench consultants they fit, and the bench sales team sees them all in one place and contacts the vendor when there is a proper match. (The live pull and live vendor send still wait on credentials, so do not call them live yet.) It runs on the agency's own consultants (on the "bench", usually H1B/OPT/GC/USC IT consultants marketed C2C), matched to C2C requirements found on US job boards and vendor emails.

The four trust guarantees (visa and tax as hard filters; one send per end client; nothing sent without a human click; every send on the record) are listed with their enforcing tests in docs/PROJECT_PLAN.md, section 1. Keep them in step with apps/web/components/auth/guarantees.tsx.
```
Dice / Indeed / LinkedIn / vendor emails → find C2C requirements → match bench consultants
→ prepare & verify (tailored resume + checks) → "Apply" button → source site / vendor email → track submissions → bench dashboard
```

**Secondary module: Recruitment (client job orders → submittal to the client).** It shares the codebase and database and is off by default per agency (`recruitment_enabled`, ADR 017). Its flow is job order → parse → match → outreach → pre-screen → submittal → approval → client. Interview scheduling, nudges and the KPI dashboard are built but parked. Do not lead with it, demo it first or pitch it as the core.

**Immediate business goal:** The Monday 5 Oct 2026 office test is past. The current goal is the **bench module pilot** (BS0–BS8, see PROJECT_PLAN status): **real employees, real consultant data and real requirements**, to **automate the Bench Sales team**. The bench flow (C0–C3 and BS0–BS6, plus the BS7 switch) is built and verified end to end on the Docker stack (see section 4); what is left for the live test is credentials and live-source checks (section 5).

**Bench pilot targets (30 days, the main metrics):** 3x requirements reviewed per recruiter/day, +50% submissions/day, posting-to-submission under 2 h, −25% average days on bench, near-zero eligibility/duplicate rejections.
**Recruitment metrics (time-to-submit, submit-to-interview, submit-to-start) apply only if the Recruitment module is later switched on.**

---

## 2. Non-negotiable product rules

_Numbering follows PROJECT_PLAN section 1. CLAUDE.md numbering governs in code and reviews (human submit = CLAUDE.md rule 15)._

1. **Human in the loop** — nothing goes to a client or vendor without a recruiter's approval. A client submittal waits in an approval queue; approval is tied to the exact write-up and resume that were reviewed.
2. **Multi-tenant from day one** — every row has `agency_id`; isolation enforced in Postgres (row-level security), not just in code.
3. **Everything is an event** — every action writes to the `activities` table (powers the activity feed and analytics).
4. **Configurable, not hardcoded** — screening questions, templates, rules, limits live in per-agency settings.
5. **Integrations use the adapter pattern** — core never talks to Bullhorn/Ceipal/Dice etc. directly.
6. **Truthful profiles only** — resume tailoring and submittal write-ups may reword, reorder, emphasize; they never add skills, employers, dates, certifications or projects (each claim must trace to the resume).
7. **A human clicks the final Submit** — the portal prepares everything and opens the source page; the Chrome extension fills forms but never submits.
8. **Sources are adapters** — each job site is one `SourceAdapter`; a scraper can be swapped for a licensed API.
9. **Visa and tax terms are hard filters** — a consultant is never matched to a role their visa or tax terms (C2C/W2/1099) don't allow.
10. **No duplicate submissions** — the same consultant is never sent to the same end client twice, through any vendor; client submittals have an agency-wide window (default 30 days).
11. **The AI never sees candidate names, contact details or protected attributes when ranking.** Knockouts in the pre-screen are decided by rules, never by the AI.
12. **Outreach compliance is enforced by code** — STOP and unsubscribe block per agency, texts only 8 am–8 pm in the candidate's time zone, text consent required, daily/weekly limits, opt-out wording and postal address added automatically.

---

## 3. Tech stack

| Layer | Choice |
|---|---|
| Frontend | Next.js 16.3 (App Router) + React 19.3 + TypeScript + Tailwind + shadcn/ui (`apps/web`) |
| Backend | Python 3.12 + FastAPI (`apps/api`), managed with `uv` |
| DB | PostgreSQL 16 + pgvector; SQLAlchemy 2 + Alembic (34 migrations as of 2026-12-12, `0001_foundation` → `0034_bench_gate`) |
| Jobs | Celery + Redis, Celery beat for schedules |
| LLM | Claude API via one wrapper `app/ai/llm.py` (`LLM_MODEL`; the dev stack runs `claude-sonnet-5`), versioned prompts in `app/ai/prompts/` |
| Embeddings | Voyage (`voyage-4`, wrapper `app/ai/embeddings.py`) |
| SMS / Email | Twilio; SendGrid (send + inbound parse); IMAP/SMTP for the vendor inbox and recruiter mailboxes |
| Storage | Local disk in dev; S3/R2-compatible later |
| Docs export | python-docx + WeasyPrint |
| Browser extension | Chrome Manifest V3 (`apps/extension`) — fills Dice/Greenhouse forms, never clicks Submit |
| Dev env | Docker Compose: `db`, `redis`, `api`, `worker`, `beat`, `web` (the web container runs `next dev`) |
| Tests | pytest (API), Playwright (web + extension), CI on GitHub Actions |
| Host machine | Windows 11, Docker Desktop |

**Backend modules** (`apps/api/app/modules/`): `auth`, `candidates`, `clients`, `jobs`, `matching`, `bench`, `sources`, `requirements`, `hotlists`, `preparation`, `submissions`, `submittals`, `mailboxes`, `extension`, `vendors`, `outreach`, `prescreen`, `integrations`. Shared: `app/core` (config, db, tenancy, security, secrets, limits), `app/events` (activity log), `app/workers` (Celery app + schedules).

**Web screens** (`apps/web/app`): `dashboard`, `jobs` (list, new, detail with Overview / Matches / Outreach tabs), `candidates` (list, import, import detail, profile), `bench` (list, `hotlists`, `hotlists/[id]`, `dashboard`), `requirements` (feed, detail with the Apply sheet), `submissions` (board), `submittals` (approval queue + review sheet), `inbox`, `settings/*` (team, sources, outreach, prescreen, submittals, mailbox, extension); public pages `s/[token]` (pre-screen chat), `u/[token]` (unsubscribe), `invite/[token]`, plus `login` and `signup`.

**Commands** (Makefile, need Docker):
`make dev` (start all; web **http://localhost:3000**, API docs http://localhost:8000/api/docs) · `make migrate` · `make seed` (demo data) · `make test` (pytest + web typecheck/lint) · `make e2e` · `make lint` · `make shell` · evals: `make eval-parsing | eval-jobs | eval-matching | eval-tailoring | eval-replies | eval-submittal` (need API keys).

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
| BS1 | Requirement sources: vendor email inbox (IMAP, splits multi-requirement emails), Dice (Apify), Indeed/LinkedIn (TheirStack), hash dedupe, per-source schedule, settings page | ✅ Built — live inbox & live job-board checks need credentials |
| BS2 | C2C requirement finder: classifier (C2C/W2/1099, visa allowed/blocked, no-third-party), vendor/end-client/apply-method extraction, cross-source dedupe groups, freshness, feed with filters | ✅ Built — 100% on 50 labelled postings |
| BS3 | Bench matching + daily hotlist (requirement→consultants and consultant→requirements; hard filters; daily hotlist at 11:00 UTC) | ✅ Built — AI-ranked check needs Claude credits |
| BS4 | Prepare & verify panel: tailored resume side by side with the base (blocks any invented item; edit, hide, approve; Word/PDF); nine checks; override with logged reason; consent/RTR record | ✅ Built — real-Claude tailoring eval pending |
| BS5 | Apply button: prepare panel, then portal / LinkedIn / email vendor from the recruiter's mailbox; "Applied?" → submission row; duplicate end-client block; Chrome extension | ✅ Built — live mailbox send and a real Dice posting pending |
| BS6 | Submission tracker board (ready → applied → vendor replied → interview → placed/rejected, 48 h follow-up, CSV) + bench dashboard (7/14/30 days, vendor reply rates) + weekly owner email | ✅ Built |
| C4 | Candidate outreach by SMS + email, replies, unified inbox, opt-out compliance, AI reply classification | ✅ Built — live Twilio/SendGrid inbound and AI reply eval pending |
| C5 | AI pre-screen: public no-login chat link, knockout rules, score/summary/red flags on the match card | ✅ Built — real-Claude check pending |
| C6 | Submittal pack + approval queue: client-ready resume (no contact details) + write-up; approve → email the client or download for a portal; duplicate guard; status tracking | ✅ Built — real-Claude check and a live mailbox send pending |
| C7 | KPI dashboard + analytics | ✅ Built |
| C8–C13 | Interview scheduling, follow-up nudges, DB reactivation, ATS integrations, settings/onboarding/billing, hardening | ✅ Built, with gaps: C10 inbox reply attribution incomplete; C11 live transports external; C12 live Stripe and DB-backed billing tests pending; C13 release evidence incomplete (PROJECT_PLAN status table) |

**Milestones (bench first):** M1 Shared foundation (C0–C3) ✅ · M2 Bench pilot, the product (BS0–BS6, BS7 switch) ✅ code done, needs live credentials and real data · M3 Recruitment, secondary (C4–C7) · M4 Recruitment full workflow (C8–C10) · M5 Sellable SaaS (C11–C13).

**Verified on 2026-10-04 (Docker stack, `main`):** 1106 backend tests pass; web typecheck and lint clean; browser tests 25 of 26 (the 26th, email intake, needs `INBOUND_WEBHOOK_SECRET`); Chrome extension suite 14 of 14; UI speed on the dev server is fine (pages settle under 1.3 s, no layout shift, even with 1,000 requirements and 240 submissions); no console errors on any of 62 routes. A date-hydration bug and two stale placeholder tabs on the job page were fixed that day.

**Pilot-readiness work (R1)** — invite-only signup, password reset, candidate delete/export, legal pages, production compose — is merged to `main` (commit 29641e8).

---

## 5. What is pending / known gaps (as of 4 Oct 2026)

**Credentials and config** (status unknown at 2026-12-12; check `.env` for presence without printing values. After editing `.env`, run `docker compose up -d --force-recreate api worker beat`, because a plain `restart` does not re-read `.env`):
- `ANTHROPIC_API_KEY` and `VOYAGE_API_KEY`: status unknown at 2026-12-12. Without them: resume/JD parsing, tailoring, AI ranking and AI notes can't run (pasted requirements show "Skills not read", jobs show "Couldn't read"); matching and the pre-screen fall back to rules. The Anthropic account also needs credits.
- `INBOUND_WEBHOOK_SECRET` (emailed job orders), `INBOUND_SMS_SECRET`, Twilio SID/token/number, a SendGrid key and inbound-parse route: status unknown at 2026-12-12. `EMAIL_BACKEND=console` and `SMS_BACKEND=console`: messages are logged, not sent.
- `SECRETS_ENCRYPTION_KEY`: status unknown at 2026-12-12 (fine in development; needed for production). `REQUIREMENT_FRESH_DAYS` defaults to 14 (add it to `.env.example`).
- No vendor inbox app password (BS1 live), no recruiter mailbox app password (BS5/C6 live send), no Apify/TheirStack key (job boards).
- The seeded Demo Staffing agency has 40 bench consultants and 200 candidates; its 6 requirements are leftovers from browser tests and it has no sources or mailbox.

**Domain-expert feedback (30 Sep):**
1. Tailor only consultants who match 70–100% (not every resume). — *not implemented* (the Apply sheet tailors whoever is opened).
2. Recruiter can edit the tailored resume in the Apply panel. — *built* (edit summary, use original wording, hide/show a bullet, approve).
3. Requirement data refreshes every 1 hour. — *configurable*: each source's schedule can be set to 30 or 60 minutes.
4. Bench team is emailed on each refresh. — *not implemented* (only the weekly Monday owner email and the daily hotlist exist).
Open questions: below-70% handling, is 90%+ sent as-is, working hours vs 24 h refresh, who gets emails and when.

**Known small UI inconsistencies (none blocks a test):** the Submissions board column says "Vendor replied" but its Move-to option says "Vendor acknowledged"; the board hides "Waiting for approval" and "Withdrawn"; `/requirements/[id]` and `/bench/hotlists/[id]` ignore the Bench Sales on/off switch; a feed with only non-C2C roles shows "No C2C requirements yet" with no way to widen it; no custom 404 page; no dark-mode toggle.

**Not tested anywhere yet:** anything against real Claude, Twilio, SendGrid, a real mailbox, the live job boards or a real Dice page; the scheduled jobs (11:00 UTC hotlists, source schedules, Monday email) beyond unit tests.

**Housekeeping:** `CLAUDE.md` has all 18 project rules now, and its quality checklist is at the end of that file; old worktrees under `.claude/worktrees` can be removed.

---

## 6. Key data model (simplified)

- `agencies`, `users` (roles), `activities` (event log)
- `candidates` (+ bench fields: `is_bench`, bench status `on_bench/marketing/submitted/interviewing/placed/paused`, visa and expiry, tax terms, target rate, bench start date, owner, location prefs, consent and opt-out flags), resumes, embeddings
- `clients`, `vendors`
- `job_orders` with `kind` = client job order **or** `external_requirement` (bench requirement: tax terms, visa allowed/blocked, vendor, end client, apply method, posting URL, `dedupe_group_id`, expiry)
- `sources` + `source_runs` + raw postings (hashed), per-user mailboxes, extension tokens
- matches (score, reasons, skill chips, decisions), hotlist runs/items
- tailored resumes, verifications, overrides, RTR records
- `submissions` (status pipeline `ready → applied → vendor_ack → interview → placed/rejected`, plus `pending_approval` for client submittals and `withdrawn`), submittal packs and approvals
- outreach threads/messages, contact suppressions (opt-outs); pre-screen sessions and answers

Full detail: `docs/data-model.md`.

---

## 7. How to help on this project (instructions for the assistant)

- Treat `docs/PROJECT_PLAN.md` as binding: respect scope, goals and the rules in Section 2. Don't propose new dependencies or rewrites unless necessary.
- When explaining an error, ask for: the exact command, the full traceback, the file path and the relevant `docker compose logs <service>` output.
- Commands run inside Docker on Windows (`make …` or `docker compose run --rm api …`). After editing `.env`, recreate containers with `docker compose up -d --force-recreate` (not `restart`). The api runs without reload, so restart `api worker` after backend edits.
- Open the app at `http://localhost:3000`, **not** `127.0.0.1` (Next dev blocks its scripts on that origin and forms do nothing). Use `127.0.0.1` for database URLs from a shell (`localhost` is slow).
- Any AI call must go through `app/ai/llm.py`; any embedding through `app/ai/embeddings.py`.
- Every new table must carry `agency_id` and RLS; every action must log an activity.
- Never suggest auto-submitting on third-party sites or adding facts to resumes.
- Dates shown in the UI go through the `DateTime` component (`components/date-time.tsx`), which prints UTC on the server and local time in the browser; don't call `formatDateTime` directly in server-rendered text.
- `docs/Build Status.docx` is the user's progress log: read it before starting and update it after every finished task. Its "User flow of the complete system" and "Screens and UI" sections describe every screen if you are asked to redraw or extend the UI.
- Report results with: what changed, why, files touched, checks run and their real output, remaining risks.
