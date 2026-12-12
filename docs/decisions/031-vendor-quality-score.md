# ADR 031: Vendor Quality Score

**Status:** Accepted  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

Some vendors send many reposts, stale postings or few replies. The feed should rank them lower, but never hide them.

## Decision

Score in [0, 1]:

`score = 0.5 · reply_rate + 0.3 · (1 − min(reposts_7d / 5, 1)) + 0.2 · (1 − min(age_hours / 72, 1))`

- `reply_rate` comes from `vendors/models.py` (`response_rate`), refreshed by `submissions/service.py`.
- `reposts_7d` counts postings from the same vendor company in the last 7 days (derived from `raw_postings`).
- `age_hours` is the age of the vendor's newest posting.
- The score is used only as a sort key after match status. It never filters a row out.
- Weights and caps are starting values, to be tuned from observe data.

## Consequences

- No new table. The score is computed in `modules/sources/metrics.py`.
- A test confirms that the score never removes a row from the feed.
