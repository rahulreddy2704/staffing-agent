# ADR 029: Apify Dice Allowlist

**Status:** Accepted; NOT YET IMPLEMENTED: no allowlist check found in sources/adapters/dice.py as of 2026-12-12. Do not treat the allowlist as enforced anywhere.  
**Date:** 2026-11-05  
**Deciders:** StaffPilot Core Team (operator and legal decision)

## Context

The Apify Dice scraper reads dice.com, whose terms restrict automated access. Its use is a terms-of-service risk for any agency other than the one that owns the decision.

## Decision

1. `adapters/dice.py` refuses to run for any agency not listed in env `APIFY_DICE_ALLOWED_AGENCY_IDS`.
2. The allowlist is set by the operator in the environment only. An agency admin cannot change it.
3. No agency qualifies automatically, Devfi included. Devfi's agency id is added explicitly, so the existing Devfi configuration keeps working.
4. A refused run is written as an activity row.
5. Alert emails that mention Dice are read from the agency's inbox (BS10). Dice links are never fetched.

## Consequences

- Adding an agency to the allowlist is an operator action, recorded in the deployment config.
- Even allowlisted use remains a legal decision; this ADR records the owner's decision, not legal advice.
