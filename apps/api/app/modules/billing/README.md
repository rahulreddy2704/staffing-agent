# Billing Module

Per-recruiter-seat subscription billing with Stripe, trial periods, and usage metering (SMS segments, AI calls).

## Key Concepts

- **Trial Plan**: 14 days, 5 seats, 100 SMS segments/month, 500 AI calls/month.
- **BillingState**: Derived state (internal/trial/subscribed/lapsed) from agency + BillingAccount.
- **Seat Limits**: `ensure_seat_available()` on invite/accept; user deactivate/reactivate frees seats.
- **Usage Metering**: Atomic counters with 80% soft warning, 100% hard block.
- **Stripe Webhook**: HMAC-SHA256 signature verification, idempotent by event ID.
- **ContextVar**: `current_agency_id` for AI usage in async contexts (Celery, no session).
- **Multi-tenancy**: Every table has `agency_id`, RLS policies, FK to Agency.

## Activities

- `billing.customer_created`, `billing.checkout_started`, `billing.portal_opened`, `billing.seats_change_requested` (`service.py`)
- `billing.usage_warning` (`usage.py`)

## Files

| File | Purpose |
|------|---------|
| `models.py` | BillingAccount, UsageCounter, BillingEvent (RLS, FK) |
| `plans.py` | Stripe plan definitions (Starter, Team, Agency) |
| `state.py` | Derive BillingState from agency + subscription |
| `usage.py` | Meter SMS/AI, check limits, record with soft warning |
| `service.py` | High-level ops: overview, checkout, seats, invite seat checks |
| `router.py` | GET /billing, POST checkout/portal/seats/webhook |
| `webhook.py` | Verify signature, idempotency, route events |
| `webhook_events.py` | Handle subscription created/updated/deleted |
| `tasks.py` | Celery tasks (send usage warnings) |

## Common Tasks

### Check billing state
```python
from app.modules.billing.state import derive

state = derive(db, agency_id)
print(state.mode)  # "trial", "subscribed", "lapsed"
```

### Ensure seats available before invite
```python
from app.modules.billing.service import ensure_seat_available

ensure_seat_available(db, agency_id)  # Raises if full
```

### Meter AI usage
```python
from app.modules.billing.usage import ai_call_allowed, record_ai_call

if not ai_call_allowed(agency_id):
    raise LimitExceededError("AI limit reached")
record_ai_call(agency_id)
```

### Count SMS segments
```python
from app.modules.billing.usage import sms_segments

segs = sms_segments("Hello 👋")  # UCS-2, returns 1
```

## Testing

- **FakeBillingProvider**: Logs all calls; use `billing_provider` fixture in conftest.
- **Webhook signature verification**: Tests mock `Stripe-Signature` header.
- **Tenant isolation**: RLS enforced; each agency sees only its own billing rows.
- **Usage metering**: Atomic upsert tested with concurrent access.

## Config

| Setting | Default | Use |
|---------|---------|-----|
| STRIPE_SECRET_KEY | (none) | Live Stripe; tests use FakeBillingProvider if unset |
| STRIPE_WEBHOOK_SECRET | (none) | Verify webhook signatures |
| STRIPE_PRICE_* | (none) | Stripe price IDs for plans |
| BILLING_TRIAL_DAYS | 14 | Trial expiry |
| BILLING_TRIAL_SEATS | 5 | Trial seat limit |
| BILLING_TRIAL_SMS_SEGMENTS | 100 | Trial SMS quota |
| BILLING_TRIAL_AI_CALLS | 500 | Trial AI quota |
| STRIPE_WEBHOOK_TOLERANCE_SECONDS | 300 | Reject events older than this |

## See Also

- ADR 023 (docs/decisions/023-billing-architecture.md)
- BillingProvider protocol (app/modules/integrations/billing_provider.py)
- Auth seat checks (app/modules/auth/service.py)
