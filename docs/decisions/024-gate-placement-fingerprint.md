# ADR 024: Gate Placement and Fingerprint

**Status:** Accepted  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

Every new posting a source fetched became a requirement and an AI parse. Most postings cannot be filled by any active bench consultant, and each one costs an AI call and feed space.

## Decision

1. The gate runs inside `requirements/ingest.py` `ingest_one()`, after the raw posting is loaded and before `service.create_requirement()`. The AI parse is queued only by `create_requirement()`, so a rejected posting gets no AI call.
2. The gate is rules only: `classifier.classify()`, `extract` (title, end client, location) and `matching/skills.py` vocabulary. No LLM.
3. Steps run in order, and each records one reason code: `stale`, `not_us`, `c2c_missing` / `terms_blocked`, `duplicate`, `no_bench_fit`, `empty_bench`.
4. Gate fingerprint = normalized title + rules-extracted end client (when present) + city/state + sorted extracted skills. The post-parse dedupe in `requirements/dedupe.py` is unchanged.
5. Bench fit reuses `matching/fit.evaluate()` unchanged. The gate builds `RequirementTerms` from rules fields. The visa and tax filter is never re-implemented (rule 17).

## Consequences

- Rejected postings cost no AI call (asserted in tests through `ai_calls`).
- Rules accuracy is unproven until observe data is reviewed (ADR 026).

**Observe mode (as in code, 2026-12-12):** the gate records a `gate_decisions` row with status `observed` and blocks nothing. The posting is ingested as before (`requirements/gate.py`, `ingest.py`). Whether the AI parse runs for observed postings follows from that ingest path; it is not stated in this ADR. See `gate.py`.
- Protected attributes are not used (rule 7).
