# StaffPilot: Architectural Audit & Production Readiness Recommendations

Advisory. Where this file conflicts with CLAUDE.md or docs/PROJECT_PLAN.md, those win.

> **Target Audience:** Engineering team, technical leads, and AI coding agents working on the StaffPilot codebase.  
> **Repository:** `rahulreddy2704/staffing-agent`  
> **Date:** October 2026  
> **Core Mandate:** High-impact, minimal-bloat recommendations with exact file anchors, implementation rationales, and verification commands.

---

## Table of Contents
1. [Executive Summary & Stack Overview](#1-executive-summary--stack-overview)
2. [100% Docker-Free Architecture & Dev/Deploy Scripts](#2-100-docker-free-architecture--devdeploy-scripts)
3. [Python Code Standards, Mypy Type Safety, Black & E2E Testing](#3-python-code-standards-mypy-type-safety-black--e2e-testing)
4. [Production Deployment & Infrastructure (Lightweight VPS & Caddy)](#4-production-deployment--infrastructure-lightweight-vps--caddy)
5. [Platform Maintainer Portal, CMS & Legal Audit Hub](#5-platform-maintainer-portal-cms--legal-audit-hub)
6. [Database Architecture & Vector Performance](#6-database-architecture--vector-performance)
7. [Authentication Flow: Google/Microsoft OAuth as Primary](#7-authentication-flow-googlemicrosoft-oauth-as-primary)
8. [Logging, Observability & Server Debugging](#8-logging-observability--server-debugging)
9. [UI / UX & Recruiter Ergonomics (Powered by good-css.com)](#9-ui--ux--recruiter-ergonomics-powered-by-good-csscom)
10. [SEO, Social Previews & Stealth robots.txt](#10-seo-social-previews--stealth-robotstxt)
11. [Transactional Email Auditing & Deliverability](#11-transactional-email-auditing--deliverability)
12. [Data Retention, Privacy & Legal Skeleton Audits](#12-data-retention-privacy--legal-skeleton-audits)

---

## 1. Executive Summary & Stack Overview

StaffPilot is an AI fulfillment and recruiting automation engine designed for US staffing agencies. It unifies two distinct directional workflows under a single multi-tenant database:
1. **Recruiting Flow (Client Job Orders → Submittal):** Ingests client job orders, parses them with LLMs, performs hybrid retrieval (pgvector + BM25 keywords), automates candidate outreach (Twilio/SendGrid), conducts conversational pre-screens, and prepares client submittal packs for recruiter approval.
2. **Bench Sales Flow (Bench Consultants → C2C Requirements):** Ingests requirements from vendor emails (IMAP) and job boards (Dice via Apify, LinkedIn/Indeed via TheirStack), deduplicates C2C roles, runs bench matching/hotlists, tailors resumes with mathematical zero-hallucination verification (`trace.py`), and assists recruiters with 1-click applications via a Chrome extension.

### Core Stack
* **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Celery, Pydantic v2, managed with `uv`.
* **Database:** PostgreSQL 16 with `pgvector` (0.3.6+), Row-Level Security (RLS) on `agency_id`, restricted role `staffpilot_app`.
* **Frontend:** Next.js 16.4.3 (App Router, standalone output; the code in `apps/web/package.json` is the source), React 19.3, Tailwind CSS v4, Radix UI primitives, `good-css` principles.
* **AI & Embeddings:** Anthropic Claude (`claude-sonnet-5` / `claude-opus-5`), Voyage AI (`voyage-4`, 1024-dim vectors).
* **Browser Extension:** Chrome Manifest V3 (`apps/extension`).

---

## 2. 100% Docker-Free Architecture & Dev/Deploy Scripts

### The Problem
The current development workflow defaults to Docker Compose with 6 running containers (`api`, `worker`, `beat`, `web`, `db`, `redis`). Across all operating systems, this creates severe overhead:
* **Windows 11 (WSL2):** The `vmmem` process expands to consume 50–80% of host RAM unless capped in `.wslconfig`; 9P filesystem translation introduces noticeable file-read lag.
* **macOS (Apple Silicon):** Docker Desktop runs a Linux VM; volume-mounted Next.js requires `WATCHPACK_POLLING: "true"` (`docker-compose.yml:121`), causing persistent CPU spin, battery drain, and sluggish hot-reloading (2–5 seconds).
* **Budget VPS ($5–$10/mo):** Running 6 containers easily consumes 2+ GB RAM and triggers the Linux Out-Of-Memory (OOM) killer.
* **Author Note:** The authors themselves noted in `docs/decisions/003-auth-sessions.md:58` that Docker was not installed on their development machine and the entire stack was verified natively.

### Actionable Recommendations for the Agent

#### A. Automated Developer Onboarding Script (`scripts/setup_dev.sh`)
Create a single onboarding script that inspects the local machine, installs required runtimes, provisions the database, and verifies the environment:
```bash
#!/usr/bin/env bash
set -euo pipefail

echo "==> 1. Checking system dependencies (uv, node, postgresql)..."
command -v uv >/dev/null 2>&1 || { echo "Installing uv..."; curl -LsSf https://astral.sh/uv/install.sh | sh; }
command -v node >/dev/null 2>&1 || { echo "Error: Node.js (v20+) is required."; exit 1; }

echo "==> 2. Setting up Python environment..."
cd apps/api
uv sync
cd ../..

echo "==> 3. Setting up Frontend dependencies..."
cd apps/web
npm install
cd ../..

echo "==> 4. Setting up Environment Variables..."
if [ ! -f .env ]; then
  cp .env.example .env
  # Default to eager celery in local dev so Redis is not required
  sed -i.bak 's/CELERY_TASK_ALWAYS_EAGER=false/CELERY_TASK_ALWAYS_EAGER=true/' .env || true
  rm -f .env.bak
fi

echo "==> 5. Provisioning Database & Roles..."
cd apps/api
uv run alembic upgrade head
echo "==> 6. Seeding initial demo data..."
uv run python ../../scripts/seed.py
cd ../..

echo "✅ Dev environment ready! Run ./scripts/start_dev.sh to launch."
```

#### B. Concurrent Dev Launcher (`scripts/start_dev.sh`)
```bash
#!/usr/bin/env bash
set -euo pipefail

trap 'kill 0' SIGINT SIGTERM EXIT

echo "Starting StaffPilot API on http://127.0.0.1:8000..."
(cd apps/api && uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --timeout-keep-alive 75) &

echo "Starting StaffPilot Web on http://localhost:3000..."
(cd apps/web && npm run dev) &

wait
```

#### C. Zero-Redis "Eager" Development Mode
* In `.env`, set `CELERY_TASK_ALWAYS_EAGER=true`.
* Tasks (resume parsing, imports, match reranking) execute synchronously inline during the API request. Developers do not need to run Redis, `celery worker`, or `celery beat` processes just to build or test features.

---

## 3. Python Code Standards, Mypy Type Safety, Black & E2E Testing

### Actionable Recommendations for the Agent

#### A. Rich Class & Method Docstrings (No Inline Clutter)
* **The Rule:** Strictly forbid trivial inline comments that merely re-state code (e.g. `# fetch from db`, `# return response`).
* **The Standard:** Write detailed, structured docstrings for all modules, classes, and methods:
  * **Summary:** Concrete explanation of what the component/function does and its business rationale.
  * **Args:** Parameter names, types, and constraints (e.g. UUID, tenant bounds).
  * **Returns:** Return type and structure.
  * **Raises:** Explicit domain exceptions (e.g. `TenantIsolationError`, `LLMRefusalError`).
  * Inline comments are permitted *only* for non-obvious mathematical formulas or complex concurrency row-locking rationale.

#### B. Strict Type Safety with Mypy
* **File to modify:** `apps/api/pyproject.toml`
* Add `mypy` to the dev dependency group and configure strict static analysis:
```toml
[dependency-groups]
dev = [
    "mypy>=1.14",
    "pytest>=8.3",
    "ruff>=0.8",
]

[tool.mypy]
python_version = "3.12"
strict = true
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
disallow_any_generics = false
plugins = ["pydantic.mypy"]
```
* **Command:** `cd apps/api && uv run mypy app`

#### C. Black-Compatible Formatting via Ruff
* Ensure code formatting is 100% compliant with **Black** standards (line length 100, double quotes, trailing commas).
* Enforce via `ruff`:
```toml
[tool.ruff.format]
quote-style = "double"
indent-style = "space"
line-ending = "auto"
```
* **Commands:** `uv run ruff format .` and `uv run ruff check --fix .`

#### D. Testing Policy: Strictly End-to-End (E2E) Flow Tests Only
Superseded: CLAUDE.md rule 9 requires tests for every service function; keep unit tests for service functions and add end-to-end tests for flows.

---

## 4. Production Deployment & Infrastructure (Lightweight VPS & Caddy)

### The Problem
Running 6 Docker containers on a $5–$10/month VPS (1–2 GB RAM from Hetzner or DigitalOcean) leads to memory exhaustion and random crashes.

### Actionable Recommendations for the Agent

#### A. Caddy Reverse Proxy (Auto-SSL & HTTP/3)
Install Caddy natively on the VPS (`sudo apt install caddy`). Configure `/etc/caddy/Caddyfile`:
```caddy
staffpilot.yourdomain.com {
    encode gzip zstd

    # Route API requests to FastAPI
    handle /api/* {
        reverse_proxy 127.0.0.1:8000
    }

    # Route all UI & page requests to Next.js Standalone
    handle {
        reverse_proxy 127.0.0.1:3000
    }
}
```

#### B. Linux Systemd Process Supervision
Create standard systemd unit files on the VPS:
1. `/etc/systemd/system/staffpilot-api.service`: `uv run uvicorn app.main:app --workers 2 --host 127.0.0.1 --port 8000`
2. `/etc/systemd/system/staffpilot-web.service`: `node apps/web/.next/standalone/server.js` (PORT=3000)
3. `/etc/systemd/system/staffpilot-worker.service`: `uv run celery -A app.workers.celery_app worker --concurrency 2`
4. `/etc/systemd/system/staffpilot-beat.service`: `uv run celery -A app.workers.celery_app beat`

#### C. Automated VPS Deployment Script (`scripts/deploy.sh`)
```bash
#!/usr/bin/env bash
set -euo pipefail

cd /opt/staffpilot
echo "==> 1. Pulling latest code..."
git pull origin main

echo "==> 2. Syncing Python dependencies & running migrations..."
cd apps/api
uv sync --frozen --no-dev
uv run alembic upgrade head

echo "==> 3. Building Next.js Standalone Frontend..."
cd ../web
npm ci
npm run build

echo "==> 4. Gracefully restarting Systemd services..."
sudo systemctl restart staffpilot-api staffpilot-web staffpilot-worker staffpilot-beat

echo "==> 5. Verifying system health..."
curl -f http://127.0.0.1:8000/api/v1/health || exit 1
echo "✅ Deployment successful and verified!"
```

---

## 5. Platform Maintainer Portal, CMS & Legal Audit Hub

### The Problem
StaffPilot enforces strict multi-tenancy via Postgres Row-Level Security (`app.agency_id`). The API connects as `staffpilot_app`, which owns no tables and has no bypass flags.
* **The Blind Spot:** Currently, **the platform maintainer has zero visibility into aggregate system health**, no CMS to publish articles/case studies, and no audit oversight to verify legal compliance records.

### Actionable Recommendations for the Agent

#### A. Super-Admin Role & Security Definer Lookups
* **Super-Admin Flag:** Add an `is_superadmin: bool` column on the `users` table.
* **Security Definer Procedures:** Following the existing security pattern (`cross_tenant_lookup` in `apps/api/app/core/tenancy.py:91`), create dedicated PostgreSQL functions that return cross-agency data safely:
  * `lookup_platform_stats()`: Counts of total agencies, active recruiters, candidates, jobs, and submissions.
  * `lookup_platform_agencies()`: Agency names, plan tiers, seat counts, storage usage, and active feature toggles.
  * `lookup_platform_source_health()`: Status, last run timestamp, and error traces of all external sources (Apify, TheirStack, IMAP inboxes).
  * Design review needed against CLAUDE.md rule 1 and rule 4 before implementation.

#### B. Maintainer Backend Endpoints (`apps/api/app/modules/admin/`)
* `GET /api/v1/admin/overview`: Aggregate system KPI cards.
* `GET /api/v1/admin/agencies`: Searchable directory of agencies.
* `PATCH /api/v1/admin/agencies/{id}`: Toggle feature flags (`bench_sales_enabled`, `recruitment_enabled`) or seat limits.
* `GET /api/v1/admin/ai-spend`: Breakdown of Anthropic Claude and Voyage AI tokens per agency.
* `POST /api/v1/admin/impersonate/{agency_id}`: Issue a short-lived (15-minute) support session token scoped to that agency. Every action is logged in `activities` with `actor_type: "platform_admin"`.

#### C. Built-in Content Management (Blog Posts & Testimonials)
Empower maintainers and founders to publish marketing and social proof without code changes:
1. **Blog CMS:** Manage articles in `content_posts` table (or sync from `content/blog/*.md`):
   * Title, slug, author, published date, markdown content, tags, SEO meta title & description.
   * Public routes: `/blog` and `/blog/[slug]`.
2. **Editorial Testimonials CMS:** Manage client case studies and reviews in `content_testimonials` table:
   * Client quote, recruiter/agency name, verified metric callout (e.g. `"+50% submissions/day"`, `"-25% bench time"`), company logo.
3. **Dual Agent-Assisted Markdown Publishing:**
   * Allow AI agents to draft new articles or case studies as markdown files (`content/blog/*.md` and `content/testimonials/*.md`).
   * Provide a one-click **"Sync Markdown Content"** button in `/admin` that ingests new `.md` files into the database cache, giving the team the flexibility to write either via the Admin GUI or via automated agent pull requests.

---

## 6. Database Architecture & Vector Performance

### Actionable Recommendations for the Agent

#### A. Add HNSW Vector Index for Match Scaling
* **File:** `apps/api/migrations/versions/0002_candidates.py`
* **Finding:** Candidates have an embedding column (`Vector(1024)`), but no vector index was created. When an agency exceeds 5,000 candidates, similarity search (`<=>` cosine operator) performs a full table scan.
* **Action:** Create a new Alembic migration:
```python
def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_candidate_embeddings_hnsw "
        "ON candidate_embeddings USING hnsw (embedding vector_cosine_ops) "
        "WITH (m = 16, ef_construction = 64);"
    )
```
* **Performance Gain:** Query latency drops from 3,500ms down to <10ms for 50,000+ candidate pools (unmeasured claim; no benchmark recorded).

#### B. Composite Indexing for Common Tenant Filters
* Add compound indexes in a new migration to speed up feed queries:
  * `candidates(agency_id, is_bench, bench_status)`
  * `job_orders(agency_id, kind, status)`
  * `submissions(agency_id, candidate_id, status)`

#### C. Explicit SQLAlchemy Connection Pool Sizing
* **File:** `apps/api/app/core/db.py:96`
* Expose pooling parameters in `apps/api/app/core/config.py`:
```python
db_pool_size: int = Field(default=15, ge=5, le=50)
db_max_overflow: int = Field(default=10, ge=0, le=30)
db_pool_timeout: int = Field(default=30, ge=5)
```
Pass them explicitly to `create_engine()`.

#### D. Lock Timeouts on Advisory Locks
* Always execute `SET LOCAL lock_timeout = '5s'` before acquiring transaction advisory locks (`pg_advisory_xact_lock`) to prevent stuck worker deadlocks.

---

## 7. Authentication Flow: Google/Microsoft OAuth as Primary

### The Philosophy
In corporate US staffing agencies, recruiters do not want to manage separate passwords. **Google Workspace and Microsoft 365 OAuth 2.0 PKCE must be the primary, default login methods**. Email/password authentication is preserved only as a secondary fallback.

### Actionable Recommendations for the Agent

#### A. OAuth 2.0 PKCE Implementation (`apps/api/app/modules/auth/oauth.py`)
1. Implement providers for **Google** (`https://accounts.google.com/.well-known/openid-configuration`) and **Microsoft** (`https://login.microsoftonline.com/common/v2.0/.well-known/openid-configuration`).
2. **Automatic Domain Matching (Zero-Friction Onboarding):**
   * When a recruiter signs in with `sarah@apexstaffing.com`, extract the domain `@apexstaffing.com`.
   * Check if an active agency exists with `allowed_domains` containing `apexstaffing.com`.
   * If yes, automatically provision `sarah@apexstaffing.com` with the `recruiter` role in that agency and issue the `sp_session` cookie immediately.
   * Eliminates the need for manual invite links for corporate agency staff.
   * Design review needed against CLAUDE.md rule 1 and rule 4 before implementation.

#### B. Fallback Password & Recovery (Secondary Only)
* Retain email/password as an optional secondary tab on `/login` ("Sign in with email").
* Implement `POST /api/v1/auth/forgot-password` and `POST /api/v1/auth/reset-password` using single-use signed HMAC tokens (`derive_url_token`) expiring in 60 minutes.

#### C. Common-Sense UI/UX: In-App Re-Authentication Modal
* **Problem:** If a recruiter's 12-hour session expires while drafting a custom job order or candidate note, clicking "Save" causes a 401 redirect to `/login`, losing all unsaved form input.
* **Action:**
  1. Add a frontend HTTP response interceptor in `apps/web/lib/api-client.ts`.
  2. If a mutating request returns `401 Unauthorized`, suppress the page redirect.
  3. Pop an in-app modal: *"Your session expired. Enter your password or click Google Login to resume."*
  4. Upon successful re-authentication, replay the pending request payload seamlessly without wiping the recruiter's form.

---

## 8. Logging, Observability & Server Debugging

### Actionable Recommendations for the Agent

#### A. Correlation ID Middleware (`X-Request-ID`)
1. Add a FastAPI middleware assigning `uuid7` or `uuid4` to `request.state.request_id` and setting `X-Request-ID` in response headers.
2. Store in a `ContextVar` and pass `request_id` in Celery task headers:
   ```python
   task.apply_async(args=[...], headers={"request_id": current_request_id()})
   ```
3. Include `[request_id=...] [agency_id=...]` in every log statement across both the API and workers.

#### B. Structured JSON Logging for Production
* In `production` environment, output single-line JSON logs containing `timestamp`, `level`, `request_id`, `agency_id`, `user_id`, `endpoint`, and `latency_ms`.

#### C. Sentry Exception Tracking
* Add `sentry-sdk[fastapi,celery]` to `apps/api/pyproject.toml`. Capture unhandled 500s with full stack traces and Celery task metadata.
* **Status:** Already present (`apps/api/pyproject.toml`, `apps/api/app/core/monitoring.py`); the PII-stripping setting is in place per the 2026-10-26 results; no new dependency needed.

#### D. AI Cost & Token Telemetry
* Record token usage in an `ai_usage_logs` table (`agency_id`, `model`, `prompt_name`, `input_tokens`, `output_tokens`, `latency_ms`) to track AI expenditures per feature.

---

## 9. UI / UX & Recruiter Ergonomics (Powered by good-css.com)

### Actionable Recommendations for the Agent

#### A. Install and Reference the good-css Skill
* **Primary Reference:** The agent must reference [good-css.com](https://good-css.com) before writing or refactoring styles.
* **Skill Installation:** If not already available in the agent workspace, install it via:
  ```bash
  npx skills@latest add vojtaholik/good-css
  ```
  *(The skill is also preserved in `.claude/skills/good-css/SKILL.md` and `~/.gemini/config/skills/good-css/SKILL.md`)*.

#### B. Core Styling Standards
1. **Logical Properties Over Physical Directions:**
   * Write `margin-block`, `margin-inline`, `padding-block`, `padding-inline` (Tailwind `mbs-`, `mbe-`, `pis-`, `pie-`) in place of top, bottom, left, and right.
2. **Fluid Typography & Spacing via `clamp()`:**
   * Use `clamp(1rem, 0.8rem + 1vw, 1.5rem)` for typography and section padding that scales smoothly between mobile and desktop without awkward breakpoint staircases.
3. **OKLCH Color Tokens & Accessible Contrast:**
   * Use `oklch()` color spaces and `color-mix(in oklch, ...)` for subtle hover states and light/dark theme tokens.
4. **Accessible Keyboard Navigation (`:focus-visible`):**
   * Never set `outline: none`. Provide high-contrast, double-ring focus states for keyboard users (`:focus-visible`), remaining invisible on mouse clicks.
5. **Touch-Gated Hover:**
   * Wrap hover animations in `@media (hover: hover) and (pointer: fine)` so mobile taps never leave stuck hover states on buttons or cards.

#### C. Functional UI Enhancements
1. **Power-User Keyboard Shortcuts:**
   * `J` / `K`: Navigate requirements and candidate lists.
   * `A`: Open Apply / Preparation sheet.
   * `X`: Dismiss / Reject requirement.
   * `Esc`: Close drawer / sheet.
2. **LocalStorage Draft Auto-Save:** Automatically sync text drafts every 5 seconds to protect recruiters against accidental tab closures.
3. **Mobile-Optimized Pre-Screen Chat (`/s/[token]`):** Use `100dvh` container, dynamic virtual keyboard handling, and 48px touch targets for candidate mobile interactions.

---

## 10. SEO, Social Previews & Stealth robots.txt

### The Problem & Security Anti-Pattern
A common developer mistake is putting `Disallow: /admin` in `robots.txt`. **This is an information leak** that tells bots and malicious scanners where sensitive administrative endpoints live.

### Actionable Recommendations for the Agent

#### A. Clean, Welcoming `robots.txt` (`apps/web/public/robots.txt`)
Allow web crawlers to discover all public content while remaining completely silent about administrative paths:
```txt
User-agent: *
Allow: /

Sitemap: https://staffpilot.dev/sitemap.xml
```
* **Stealth Admin Route Protection:** Protect `/admin` via strict server-side middleware and authentication. If an unauthenticated user visits `/admin`, return an indistinguishable `404 Not Found` rather than a `401 Unauthorized` or `403 Forbidden` login challenge.

#### B. Dynamic `sitemap.xml` (`apps/web/app/sitemap.ts`)
Generate dynamic sitemaps covering:
* Marketing homepage (`/`)
* Public features & pricing pages
* Published blog articles (`/blog/[slug]`)
* Customer case studies & testimonials (`/testimonials`)

#### C. Rich OpenGraph & Social Preview Cards
* In `apps/web/app/s/[token]/layout.tsx` (candidate pre-screen), provide rich OpenGraph metadata:
  ```typescript
  export const metadata: Metadata = {
    title: "Candidate Pre-Screening Interview | StaffPilot",
    description: "Complete your quick interactive pre-screening interview.",
    openGraph: {
      title: "StaffPilot Pre-Screening",
      description: "Complete your quick interactive pre-screening interview.",
      type: "website",
    },
  };
  ```

---

## 11. Transactional Email Auditing & Deliverability

### Actionable Recommendations for the Agent

#### A. Database Email Logging Table (`email_logs`)
Every email sent by the platform (invites, outreach messages, submittal packs, vendor communications) must be recorded in the database for tracking, deliverability analysis, and audit trails:
```python
class EmailLog(Base, TenantScoped, UUIDPrimaryKey, Timestamps):
    __tablename__ = "email_logs"
    recipient: Mapped[str] = mapped_column(String(255), index=True)
    sender: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(300))
    template_name: Mapped[str | None] = mapped_column(String(100))
    message_id: Mapped[str | None] = mapped_column(String(255), index=True)
    status: Mapped[str] = mapped_column(String(50), default="sent") # sent, delivered, bounced, failed
    error_message: Mapped[str | None] = mapped_column(Text)
```

#### B. SendGrid Event Webhook Listener (`POST /api/v1/inbound/email-events`)
1. Ingest `bounce`, `dropped`, and `spamreport` webhook payloads from SendGrid.
2. Update the corresponding `email_logs.status`.
3. Automatically insert a record into `contact_suppressions` to prevent future messages to bad email addresses, protecting the agency's domain reputation.

#### C. TCPA Compliance: Safe Window for SMS
* When candidate state or time zone is ambiguous, restrict automated SMS outreach to the nationwide safe window (**12 PM – 5 PM EST**) to guarantee full compliance with TCPA quiet-hours regulations (unsourced; legal review required before use).

---

## 12. Data Retention, Privacy & Legal Skeleton Audits

### The Legal Context
In the US staffing industry, agencies are subject to federal and state labor regulations (EEOC, OFCCP, Department of Labor) requiring retention of hiring records, job submittals, and applicant communications for statutory retention periods (typically 1 to 3 years; unsourced; legal review required before use).

### Actionable Recommendations for the Agent

#### A. Strictly No Permanent Hard Deletion (Soft Deletes Only)
* **Rule:** Never execute SQL `DELETE` on users, candidates, or submittals.
* Add `deleted_at: datetime | None` and `is_active: bool` across core tenant entities.
* Soft-deleted candidates and users are immediately hidden from active UI feeds, recruiter searches, and matching engines.

#### B. Right to Erasure / Privacy Requests: The "Skeleton Audit Record" Pattern
When a candidate or former employee requests data deletion under CCPA, GDPR, or state privacy laws:
1. **Redact and Anonymize Personal Identifiable Information (PII):**
   * Clear out resume text, attachments, phone number, and physical address.
   * Replace `full_name` with `[Anonymized Candidate #1234]`.
   * Replace `email` with a cryptographically hashed pseudonym (`anonymized_hash@redacted.local`).
2. **Preserve Immutable Skeleton Audit Records:**
   * Keep the timestamped historical records in the `activities` table and `submissions` table (e.g. *Candidate submitted to End Client X on Oct 12, rejected due to visa constraint*).
   * This preserves statutory compliance audit trails for EEOC/OFCCP regulatory defense while fully honoring candidate privacy by expunging all sensitive personal data.
3. **Admin Panel Compliance Viewer:**
   * Allow platform administrators to view anonymized compliance audit trails directly in the `/admin` portal if an agency faces a regulatory inquiry.

---

## Verification & Implementation Protocol

When an AI coding agent implements any of the suggestions above, it must adhere strictly to the repository governance guidelines:
1. **Tests:** Superseded: CLAUDE.md rule 9 requires tests for every service function; keep unit tests for service functions and add end-to-end tests for flows.
2. **Minimal Diff Principle:** Reuse existing project utilities (`app.core.db`, `app.core.security`, `app.core.tenancy`). Do not introduce unnecessary third-party wrapper dependencies.
3. **Activity Logging:** Ensure any new database write operation creates an accompanying audit entry in the `activities` table.
4. **Tenant Isolation:** Ensure any new database table includes `agency_id`, foreign keys with `same_agency_fk`, and is protected by PostgreSQL Row-Level Security.
5. **Modern Styling:** Check `good-css` guidelines before writing or refactoring any UI component.
