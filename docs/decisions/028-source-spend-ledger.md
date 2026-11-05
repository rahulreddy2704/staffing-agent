# ADR 028: Source Spend Ledger

**Status:** Accepted  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

The C12 usage metering (`billing/usage.py`) tracks SMS segments and AI calls per agency. It has no source dimension, and source fetches cost money with no record of it.

## Decision

1. `source_daily_stats` (agency, source, day) holds `fetched`, `passed`, `rejected` (reason counts), `est_cost_micros`, `soft_warned_at`, `hard_stopped_at`.
2. Budgets follow the `billing/usage.py` pattern: check before the fetch, record after it, warn once at 80%, stop at 100%, email owners through a Celery task, write an activity row.
3. Cost is an estimate constant per adapter, labelled as an estimate, not an invoice.
4. The C12 alert path is reused by pattern and not imported, so billing code is not coupled to sources. Extracting a shared helper is a later decision.

## Consequences

- Budget stops halt fetching for the source and alert owners once.
- Cost figures are only as good as their constants; they are tuned from observe data.
