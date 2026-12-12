# onboarding module

A setup checklist for a new agency, computed from real data on each request. Nothing is stored:
an item is done when the data exists.

## Endpoints (under `/api/v1`, signed in)

| Method | Path | What |
|---|---|---|
| GET | `/onboarding` | `{completed, total, percent, items: [{id, title, description, completed, metric}]}` |

## Checklist (from `service.py`)

| id | Done when | metric |
|---|---|---|
| `invite_team` | more than one active user | active users minus the owner |
| `add_candidates` | at least 10 candidates | candidate count |
| `create_job` | at least 1 active job order (any kind) | active job count |
| `run_match` | at least 1 match row | match count |
| `create_submittal` | at least 1 submittal pack | pack count |

## Tables

None written. Reads `users`, `candidates`, `job_orders`, `matches`, `submittal_packs`.

## Celery, settings, env

No tasks, no settings, no env vars.

## Activities

None. The module writes nothing.

## Open gaps (confirmed in code)

- Nothing is persisted, so an item that becomes false again (for example, all candidates deleted) shows as not done.
- `create_job` counts any active job order, including `EXTERNAL_REQUIREMENT` and not only client job orders.
- The checklist cannot be dismissed or reordered.
