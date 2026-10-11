# ADR 023: Billing Architecture

**Status:** Accepted  
**Date:** 2026-10-10  
**Deciders:** StaffPilot Core Team

## Context

StaffPilot needs per-recruiter-seat subscription billing with Stripe, trial periods, usage metering (SMS segments, AI calls), and strict multi-tenancy isolation via RLS.

## Decision

### 1. **BillingProvider Protocol (Strategy Pattern)**
- `BillingProvider` is a Protocol (interface) with methods: `create_customer`, `create_checkout_session`, `create_portal_session`, `set_seats`.
- `StripeBillingProvider` implements REST calls via httpx (no SDK).
- `FakeBillingProvider` logs all calls for test assertions.
- Config gate: if `STRIPE_SECRET_KEY` unset, tests and demos use FakeBillingProvider; production requires it.

### 2. **Trial Plan (14 days, 5 seats, per-plan limits)**
- Every new agency starts in "trial" mode (computed from `Agency.created_at`, not stored).
- Trial provides: 5 recruiter seats, 100 SMS segments, 500 AI calls per month.
- After trial: "lapsed" (awaiting subscription) or "subscribed" (active Stripe subscription).
- Modes: `internal` (no Stripe), `trial` (computed), `subscribed`, `lapsed`.

### 3. **BillingAccount Model (RLS, same-agency FK)**
- Tracks: Stripe customer ID, subscription ID, plan, seats, trial end date, period dates, cancel flag.
- All rows have `agency_id` and RLS policy.
- Foreign key to `Agency.id` (same agency).
- Ensures billing data cannot leak across tenants.

### 4. **Usage Metering (AtomicCounter)**
- `UsageCounter` table: atomic upsert with `period_start`, `metric`, `used` count.
- Soft limit at 80%: warns once per metric per period via background task.
- Hard limit (100%): raises `LimitExceededError`, SMS/AI are blocked.
- Metrics: `sms_segments` (GSM-7 vs UCS-2), `ai_calls`.

### 5. **Webhook Signature Verification (HMAC-SHA256)**
- Stripe sends `Stripe-Signature` header: `t=<timestamp>,v1=<hmac>`.
- Verified with `STRIPE_WEBHOOK_SECRET` per Stripe docs.
- Idempotency: `BillingEvent` tracks event ID; same ID processed only once.
- Stale event guard: events older than `STRIPE_WEBHOOK_TOLERANCE_SECONDS` rejected.

### 6. **Seat Accounting**
- `ensure_seat_available()` called on invite creation and accept.
- Counts: active users + open invites, checks against `BillingAccount.seats`.
- Blocks if: current + 1 > seats (and not in trial with unlimited seats).
- Deactivate/reactivate user endpoints manage seat lifecycle.

### 7. **AI Usage in Async Context (ContextVar)**
- LLM client has no session context (Celery task, no HTTP request).
- `current_agency_id: ContextVar[uuid.UUID | None]` set at task start.
- `ai_call_allowed()` and `record_ai_call()` use ContextVar to meter.
- Raises `LimitExceededError` if hard limit hit.

## Trade-offs

- **No SDK**: Manual Stripe API reduces dependencies; httpx is already required.
- **Computed trial mode**: No stored flag; derived from `created_at` + 14 days simplifies state.
- **Soft warning, hard block**: 80% warning is informational; hard block at 100% prevents bad states.
- **Global ContextVar**: Simple for Celery; per-agency lock if throughput requires it later.

## Alternatives Considered

1. **Stored trial flag**: Requires migration on end; computed is simpler.
2. **Full SDK usage**: Larger footprint; REST gives full control.
3. **No webhook verification**: Security risk; HMAC is standard practice.
4. **Per-agency locks**: Premature; ContextVar is sufficient for pilot.

## Risks & Mitigations

- **Stripe API downtime**: Graceful fallback; webhook retries handled by Stripe.
- **RLS bypass**: Every billing table has agency_id and FK to Agency; tests verify isolation.
- **Timezone issues**: All dates use UTC; period boundaries computed client-side.

## Examples

```python
# New agency trial
state = derive(db, agency_id)
assert state.mode == "trial"
assert state.seats == 5

# Seat check on invite
ensure_seat_available(db, agency_id)  # Raises if full

# Webhook handling
handle_webhook(db, stripe_signature, body)  # Verifies, stores event, routes

# AI metering
if not ai_call_allowed(agency_id):
    raise LimitExceededError("AI call limit reached")
record_ai_call(agency_id)
```

## Related Files

- `app/modules/billing/`: Models, plans, state, usage, service, router, webhook, tasks.
- `app/modules/integrations/billing_provider.py`: Provider implementations.
- `migrations/versions/0023_billing.py`: Schema with RLS.
- `tests/fakes.py`: FakeBillingProvider.
