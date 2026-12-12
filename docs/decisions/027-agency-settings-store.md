# ADR 027: Agency Settings Store

**Status:** Accepted  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

Per-agency settings already exist: Bench Sales and Recruitment switches, outreach texting hours and limits, pre-screen knockouts, the daily submission target. A new settings table would duplicate them.

## Decision

1. Settings stay in `agencies.settings` (JSONB), one key per module, each read through a pydantic model with a `load()` function (the `prescreen` and `outreach` pattern).
2. New keys: `bench_gate` (BS8), `source_budget` (BS9a), `feed` (BS11).
3. No new settings table. A table is used only where data is per source per day (ADR 028).

## Consequences

- Changes to these keys are written as activity rows (rule 2).
- Each pydantic model validates on read and falls back to defaults on bad data, as `prescreen` does.
