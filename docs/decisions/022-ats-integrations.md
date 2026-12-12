# C11 — ATS Integrations

**Date:** not recorded

**Decision:** One-way pull from the ATS for C11 (Bullhorn, Ceipal, JobDiva, behind adapters). The ATS is the source of truth for the records it pushes. Two-way sync is future work (see Future).

**PENDING DECISION:** the one-way pull is the default chosen 2026-12-12 pending owner review.

**Status:** In development (fake adapters for testing; live implementations require credentials)

## Problem

Recruiters use multiple systems: their ATS (job orders, candidates, interview status) and StaffPilot (AI matching, outreach, pre-screen). Changes in one system must flow to the other, but neither should lose data.

## Solution

### Architecture

**Adapter pattern** (CLAUDE.md rule 16): Each ATS is behind `ATSAdapter` protocol; swappable implementations.

```python
class ATSAdapter(Protocol):
    def pull_candidates(since, cursor) -> PullResult
    def pull_jobs(since, cursor) -> PullResult
    def push_submittal(external_id, data) -> bool
    def push_activity(external_id, data) -> bool
    def push_note(external_id, data) -> bool
    def health_check() -> tuple[bool, str]
```

**Sync flow:**
- Pull candidates and jobs since last run, hash each record
- Skip unchanged records (same hash)
- Upsert `ats_external_links` mapping local ID → external ID (ATS is source of truth for field values)
- Store cursor for next run (pagination handled per adapter)

**Push flow:**
- Submittal, activity or note is created in StaffPilot
- Look up external ID from `ats_external_links`
- Call adapter's `push_*`; if no link exists, skip (not yet synced from ATS)
- Log activity for every write

### Data Model

| Table | Purpose |
|---|---|
| `ats_connections` | One per provider per agency; stores config, encrypted secret, status, cursor, last run time |
| `ats_runs` | One sync attempt; start/end time, pulled/pushed/error counts, error log (bad records don't stop run) |
| `ats_external_links` | Maps local (candidate, job, submittal) ID to external ATS ID; unique per agency+provider+entity type+external ID; last hash for change detection |

All tables have `agency_id`, RLS policies, and same-agency foreign keys (no cross-tenant leakage).

### Conflict Rules

- **Records:** ATS is authoritative. StaffPilot record fields are replaced with ATS values on pull.
- **Edited fields:** StaffPilot keeps fields edited by users (e.g., tailored resume) even if ATS has them.
- **Bad records:** Logged in run's `error_log` JSON; sync continues (partial success is better than failure).

### Idempotence

Pushes use `ats_external_links` to look up the external ID. If it doesn't exist, the submittal hasn't been synced from ATS yet, so we skip it.
Re-running a push with the same external ID is safe (adapter implements idempotence, e.g., by external ID key).

## Implementation

### Backend

- `apps/api/app/modules/ats/`
  - `adapters/base.py` — Protocol
  - `adapters/{bullhorn,ceipal,jobdiva}.py` — Real adapters (require credentials)
  - `adapters/fakes.py` — Fake adapters for testing
  - `models.py` — SQLAlchemy tables
  - `service.py` — Connection CRUD, test, catalog
  - `sync.py` — Pull/dedupe/upsert logic
  - `router.py` — `/ats/*` endpoints (admin-only, recruitment-gated)
  - `tasks.py` — Celery tasks
  - `README.md`

- `migrations/versions/0022_ats_integrations.py` — Three tables with RLS

### Config & Secrets

- `ats_connections.config` — Non-credential settings (client ID, base URL, etc.)
- `ats_connections.secret_encrypted` — Credentials (refresh token, API key), encrypted with `app/core/secrets.py`
- Environment: `ATS_USE_FAKES=true` (default) to use fakes; `false` to use real adapters

### Routes (recruitment-gated, admin-only)

| Method | Path | Purpose |
|---|---|---|
| GET | `/ats/catalog` | List available ATS providers |
| GET | `/ats/connections` | List configured connections |
| POST | `/ats/connections` | Create connection |
| GET | `/ats/connections/{id}` | Get one connection |
| PATCH | `/ats/connections/{id}` | Update config/secret |
| DELETE | `/ats/connections/{id}` | Delete connection |
| POST | `/ats/connections/{id}/test` | Health check |
| POST | `/ats/connections/{id}/run` | Queue manual sync |
| GET | `/ats/connections/{id}/runs` | List sync runs + error log |

### Tests

- Contract tests: each adapter passes the same assertions (pull shape, health check)
- Full cycle: pull → dedupe → upsert against FakeBullhorn; verify no duplicates on re-run
- Bad records logged, sync continues
- Secrets never in responses, logs, or activity metadata
- Tenant isolation (RLS on all tables)
- Route gating

### Frontend (C12)

- `lib/ats.ts` — Types
- `components/ats/` — Connection form, test button, sync status
- `pages/(app)/settings/integrations` — Manage connections
- `pages/(app)/settings/integrations/status` — Sync runs + error log
- Settings tab in `/settings`

## Trade-offs

- **Config over code:** Per-adapter settings in `ats_connections.config`; no enum of ATS types in the schema (extensible for new ATSs).
- **ATS as source of truth:** StaffPilot candidates/jobs are synced FROM the ATS, not the reverse. Jobs are not created in StaffPilot; they come from the ATS.
- **Edited fields:** A field edited in StaffPilot is overwritten by a subsequent ATS sync. The conflict rule and a confirmation in the UI mitigate this.
- **Bad records don't stop the run:** One corrupt record won't block syncing the rest. Logged in error_log for manual inspection.

## Credentials Needed for Live Use

| Provider | Required |
|---|---|
| Bullhorn | OAuth client ID, client secret, auth URL, API username + password (or refresh token) |
| Ceipal | Email, password, API key, base URL |
| JobDiva | Client ID, username, password, token format |

Live checks: each adapter's `health_check()` proves connectivity.

## Future

- Scheduled syncs (beat entry in `workers/schedules.py`)
- Bi-directional sync (push candidates/jobs back to ATS)
- Conflict resolution UI (which version to keep on collision)
- Real adapter implementations (Bullhorn OAuth, Ceipal pagination, JobDiva v2 API)
