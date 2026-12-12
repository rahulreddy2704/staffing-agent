# ADR 026: Observe Then Enforce

**Status:** Accepted  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

Rules-only gating could wrongly reject postings the bench can fill. Blocking immediately would change what existing agencies see with no evidence of accuracy.

## Decision

1. `agencies.settings["bench_gate"]["mode"]` takes `observe` or `enforce`. Absent means `observe`.
2. `observe` records every decision with its reason and blocks nothing. Ingest is identical to today.
3. BS8 ships with `observe` as the default for 14 days.
4. Before any agency is switched to `enforce`, its per-source reason breakdown on the source health strip is reviewed.
5. `enforce` applies to new intake only. Existing requirements and their 14-day feed window are not changed.

## Consequences

- Existing ingest tests must pass unchanged in observe mode (acceptance criterion).
- Each agency's switch to enforce is an explicit owner or admin action, logged as activity.
