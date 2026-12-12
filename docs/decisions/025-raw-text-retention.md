# ADR 025: Raw Text Retention for Rejected Postings

**Status:** Accepted  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

Rejected postings must not keep their text. Some rejections, however, can change later when the bench changes, so their text is needed for a short re-check.

## Decision

1. Text is cleared at rejection for every reason except `no_bench_fit` and `empty_bench`.
2. Those two reasons keep text for 72 hours, for the BS8b re-check. A purge task clears it at 72 hours.
3. The `raw_postings` row stays as a text-free dedupe key (`body` is set to `''`; other text fields NULL or `{}`).
4. `gate_decisions` rows (fingerprint, source, agency, reason, timestamps) are deleted after `GATE_REJECT_TTL_DAYS` (default 7).
5. Stored attachments (`file_key`) for cleared rows are deleted from storage, not orphaned.
6. Re-fetch is not used for re-checks. A posting older than 72 hours is stale under the gate anyway.

## Consequences

- Purge is a Celery beat task; it writes one activity row per agency per run (rule 2).
- Text clearing is a per-row ORM update, not a bulk update (rule 1).
- If a deleted `raw_postings` row is re-fetched, it is stale and rejected again, which is cheap.

**Observe mode (as in code, 2026-12-12):** no text is cleared in observe mode. Text clearing and holds apply only in enforce mode (`requirements/gate.py`). Observe writes a `gate_decisions` row with status `observed` and the posting is ingested as before.
