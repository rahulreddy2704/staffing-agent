"""Billing (C12): an agency's Stripe subscription, its monthly usage and the events handled.

All three are tenant tables. The subscription row only exists once the agency has started a
checkout; before that (and without Stripe configured) the plan is derived from the agency
itself (billing/state.py).
"""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped

SMS_SEGMENTS = "sms_segments"
AI_CALLS = "ai_calls"
METRICS = (SMS_SEGMENTS, AI_CALLS)


class BillingAccount(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "billing_accounts"
    __table_args__ = (
        UniqueConstraint("agency_id", name="uq_billing_accounts_agency"),
        UniqueConstraint("stripe_customer_id", name="uq_billing_accounts_customer"),
        UniqueConstraint("stripe_subscription_id", name="uq_billing_accounts_subscription"),
        CheckConstraint("seats IS NULL OR seats >= 1", name="seats_positive"),
    )

    stripe_customer_id: Mapped[str | None] = mapped_column(String(100))
    stripe_subscription_id: Mapped[str | None] = mapped_column(String(100))
    # Stripe's subscription status: trialing, active, past_due, canceled, unpaid, incomplete,
    # incomplete_expired or paused. Null until the first subscription event arrives.
    status: Mapped[str | None] = mapped_column(String(30))
    # A plan key from billing/plans.py (null when the price isn't one of ours).
    plan: Mapped[str | None] = mapped_column(String(30))
    seats: Mapped[int | None]
    trial_ends_at: Mapped[datetime | None]
    current_period_start: Mapped[datetime | None]
    current_period_end: Mapped[datetime | None]
    cancel_at_period_end: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # `created` of the newest subscription event applied, so a late older one is ignored.
    last_event_at: Mapped[datetime | None]


class UsageCounter(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """What an agency used of one metered thing in one billing period. Written with an atomic
    upsert (billing/usage.py), never loaded and saved."""

    __tablename__ = "usage_counters"
    __table_args__ = (
        UniqueConstraint("agency_id", "metric", "period_start", name="uq_usage_counters_period"),
        CheckConstraint(f"metric IN {METRICS}", name="metric_values"),
        CheckConstraint("used >= 0", name="used_not_negative"),
    )

    metric: Mapped[str] = mapped_column(String(20))
    # The first day of the period: the subscription's current period, or the calendar month.
    period_start: Mapped[date] = mapped_column(Date)
    used: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    # When the owners were warned that 80% was used; once per period and metric.
    soft_warned_at: Mapped[datetime | None]


class BillingEvent(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A Stripe event already handled; the unique event id makes the webhook idempotent."""

    __tablename__ = "billing_events"
    __table_args__ = (UniqueConstraint("stripe_event_id", name="uq_billing_events_event"),)

    stripe_event_id: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(100))
    # False when the event was older than one already applied (kept for the record).
    applied: Mapped[bool] = mapped_column(default=True, server_default=text("true"))


__all__ = ["AI_CALLS", "METRICS", "SMS_SEGMENTS", "BillingAccount", "BillingEvent", "UsageCounter"]
