# ATS Integrations (C11)

Two-way sync with ATS providers: Bullhorn, Ceipal, JobDiva.

## Architecture

- `adapters/` — Each ATS is behind `ATSAdapter` protocol; real and fake implementations
- `sync.py` — Pull candidates and jobs, dedupe (by external ID), upsert with conflict rules
- `service.py` — Connection lifecycle (create, test, delete)
- `tasks.py` — Celery task that runs syncs
- `router.py` — `/ats/` endpoints for recruiter UI (admin-only, recruitment-gated)

## Data Model

- `ats_connections` — Configured connections; one per provider per agency
- `ats_runs` — One sync run; tracks pull/push counts and errors
- `ats_external_links` — Maps local IDs to external ATS IDs; used for idempotent pushes

## Pull Flow

1. Adapter fetches candidates/jobs since last successful run
2. Hash each record; skip if unchanged
3. Upsert `ats_external_links` (ATS is source of truth for field values)
4. Store cursor for next run

## Push Flow

For submittals, activities and notes:
- Look up external ID from `ats_external_links`
- Call adapter's `push_submittal`, `push_activity`, `push_note`
- If external ID doesn't exist, skip (not yet synced from ATS)

## Config & Secrets

Settings live in `ats_connections.config` (no credentials).
Encrypted credentials stored in `secret_encrypted` (decrypted only in service layer).

## Live Checks

Live integrations require:
- Bullhorn: client_id, client_secret, auth URL
- Ceipal: email, password, base URL
- JobDiva: client id, username, password

Set `ATS_USE_FAKES=true` to skip real adapters and use fakes for testing.

## Missing

Full implementations of Bullhorn, Ceipal, JobDiva adapters (requires credentials).
