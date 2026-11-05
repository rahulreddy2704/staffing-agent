# ADR 030: Cross-Agency Shared Requirement Pool (Future Work, Stub)

**Status:** Proposed (future work; not built in this phase)  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team

## Context

Several agencies may see the same vendor postings. A shared pool would avoid repeated fetches and AI parses, but it crosses the tenant boundary that the product is built on.

## Decision

No shared pool in BS8–BS11. Tenancy and row-level security stay unchanged. This ADR records the risks for a later decision:

- RLS isolation: a shared table cannot carry `agency_id` without breaking the rule that every tenant table has one.
- Dedupe leakage: fingerprints shared across agencies reveal which other agencies a vendor sent to.
- Client confidentiality: end-client names and rates may be agency-specific.
- Bench data exposure: match results must never leave the agency.
- Per-agency provider terms: a licence may forbid redistribution between tenants.

## Consequences

- No code. A future ADR must address each risk before any shared table is designed.
