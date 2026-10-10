"""What an agency's plan allows right now, derived from the agency and its subscription row.

- No Stripe configured: the `internal` plan, unlimited (development, tests, self-hosting).
- Stripe configured, no subscription yet: a trial for BILLING_TRIAL_DAYS from signup, with its
  own small allowance. After it ends the agency isn't entitled until it subscribes: no new
  teammates, and no texts or AI calls (every AI feature has a rules fallback).
- A subscription whose status is trialing, active or past_due (Stripe retries a failed payment,
  so the plan keeps working meanwhile): the plan's allowance times the seats bought.
- A canceled, unpaid, paused or expired subscription: lapsed, same restrictions as an expired
  trial. Nothing is deleted or hidden.

`seats` and the limits are None when unlimited.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.auth.models import Agency
from app.modules.billing.models import AI_CALLS, SMS_SEGMENTS, BillingAccount
from app.modules.billing.plans import plan_by_key

LIVE_STATUSES = ("trialing", "active", "past_due")

Mode = Literal["internal", "trial", "subscribed", "lapsed"]


@dataclass(frozen=True, slots=True)
class BillingState:
    mode: Mode
    plan: str
    label: str
    status: str
    seats: int | None
    limits: dict[str, int | None]
    trial_ends_at: datetime | None = None
    period_start: datetime | None = None
    period_end: datetime | None = None
    cancel_at_period_end: bool = False

    @property
    def entitled(self) -> bool:
        return self.mode != "lapsed"

    def limit(self, metric: str) -> int | None:
        return self.limits[metric]


def billing_enabled() -> bool:
    return get_settings().stripe_secret_key is not None


def derive(agency: Agency, account: BillingAccount | None, now: datetime) -> BillingState:
    settings = get_settings()
    if not billing_enabled():
        return BillingState(
            "internal", "internal", "Internal plan (no limits)", "internal", None,
            {SMS_SEGMENTS: None, AI_CALLS: None},
        )  # fmt: skip

    if account is not None and account.stripe_subscription_id and account.status:
        plan = plan_by_key(account.plan)
        label = plan.label if plan else "Subscription"
        period = {
            "period_start": account.current_period_start,
            "period_end": account.current_period_end,
            "cancel_at_period_end": account.cancel_at_period_end,
        }
        if account.status in LIVE_STATUSES:
            seats = account.seats or 1
            limits: dict[str, int | None] = (
                {SMS_SEGMENTS: plan.sms_per_seat * seats, AI_CALLS: plan.ai_per_seat * seats}
                if plan
                else {SMS_SEGMENTS: None, AI_CALLS: None}  # a price we don't know: no quota
            )
            return BillingState(
                "subscribed", plan.key if plan else "custom", label, account.status, seats, limits,
                trial_ends_at=account.trial_ends_at, **period,
            )  # fmt: skip
        if account.status not in ("incomplete",):
            return BillingState(
                "lapsed", plan.key if plan else "custom", label, account.status, 0,
                {SMS_SEGMENTS: 0, AI_CALLS: 0}, **period,
            )  # fmt: skip

    trial_end = agency.created_at + timedelta(days=settings.billing_trial_days)
    if now < trial_end:
        return BillingState(
            "trial", "trial", "Free trial", "trialing", settings.billing_trial_seats,
            {SMS_SEGMENTS: settings.billing_trial_sms_segments,
             AI_CALLS: settings.billing_trial_ai_calls},
            trial_ends_at=trial_end,
        )  # fmt: skip
    return BillingState(
        "lapsed", "trial", "Free trial", "trial_expired", 0, {SMS_SEGMENTS: 0, AI_CALLS: 0},
        trial_ends_at=trial_end,
    )  # fmt: skip


def account_of(db: Session) -> BillingAccount | None:
    return db.scalar(select(BillingAccount))


def current(db: Session, now: datetime | None = None) -> BillingState:
    """The state for the session's agency."""
    agency = db.get(Agency, db.info["agency_id"])
    if agency is None:
        raise LookupError("no agency in this session")
    return derive(agency, account_of(db), now or datetime.now(UTC))


def period_start(state: BillingState, now: datetime) -> date:
    """The usage bucket of `now`: the subscription's own period when it covers now, else the
    calendar month (UTC)."""
    if state.period_start and state.period_end and state.period_start <= now < state.period_end:
        return state.period_start.astimezone(UTC).date()
    return date(now.year, now.month, 1)
