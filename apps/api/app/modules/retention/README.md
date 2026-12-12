# retention module

Per-agency inactivity limit for candidate records, and the daily sweep that anonymises candidates
past it. Status: the defaults and the minimum are **pending legal review** (`policy.STATUS`).

## Endpoints (under `/api/v1/agency/retention`, owner or admin)

| Method | Path | What |
|---|---|---|
| GET | `/agency/retention` | `{anonymise_after_months, minimum_months, maximum_months, status}` |
| PUT | `/agency/retention` | `{anonymise_after_months}` (strict int). Must be 12 to 120; otherwise `DomainError` (HTTP status unverified) |

## Tables

None owned. The setting is stored in `agencies.settings["retention"]` as `{"anonymise_after_months": n}`.
The sweep reads and updates `candidates`.

## Rules (from `policy.py` and `sweep.py`)

- Default 24 months. A stored value outside 12 to 120, or not an int, falls back to 24.
- A candidate is swept when `greatest(updated_at, coalesce(last_contacted_at, updated_at))` is older than
  `months * 30.44` days, and the name is not already the anonymised placeholder.
- The sweep calls `candidates.erasure.anonymise_candidate(db, id, Actor.system())`. That blanks identity
  fields, removes resume files and text, and keeps the row, submissions and sent messages.
  Candidates submitted to a client are anonymised, not deleted.
- Each candidate is its own try/except with rollback; an agency's failure is logged and the run continues.
- `DELETE` on a candidate is not part of this module (`candidates/erasure.py` `delete_candidate` refuses
  when a submission was sent).

## Celery and beat

- Task `retention.sweep` (`tasks.py`), beat `retention.sweep` at 02:30 daily (`workers/schedules.py`).
  Celery timezone is UTC (`workers/celery_app.py`), so 02:30 UTC.
- Sweeps every agency found by `lookup_all_agencies` (SECURITY DEFINER). Each agency runs in `tenant_session`.

## Settings and env

No env vars. The only setting is the per-agency months value above.

## Activities

- `agency.retention_updated` (PUT, metadata `anonymise_after_months`)
- `candidate.anonymised` (from the sweep, actor is the system)

## Open gaps (confirmed in code)

- Defaults and minimum are pending legal review; the policy docstring says the submitted-candidate case is also part of that review.
- The sweep does not check Recruitment or any other feature flag; it runs for every agency.
- The PUT has no reason or confirmation step, and the sweep's effect is not previewed.
