"""Handlers for specific Stripe webhook event types."""

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.billing import plans
from app.modules.billing.models import BillingAccount

logger = logging.getLogger(__name__)


def handle_event(db: Session, event_type: str, obj: dict) -> None:
    """Route to the appropriate handler by event type."""
    if event_type == "customer.subscription.created":
        _handle_subscription_created(db, obj)
    elif event_type == "customer.subscription.updated":
        _handle_subscription_updated(db, obj)
    elif event_type == "customer.subscription.deleted":
        _handle_subscription_deleted(db, obj)
    else:
        logger.info("unhandled event type: %s", event_type)


def _handle_subscription_created(db: Session, obj: dict) -> None:
    """New subscription: save the Stripe ID and plan."""
    sub_id = obj.get("id")
    customer_id = obj.get("customer")
    status = obj.get("status")

    account = db.scalar(
        select(BillingAccount).where(BillingAccount.stripe_customer_id == customer_id)
    )
    if account is None:
        logger.warning("subscription.created for unknown customer %s", customer_id)
        return

    items = obj.get("items", {}).get("data", [])
    price_id = items[0].get("price", {}).get("id") if items else None
    plan_key = plans.plan_for_price(price_id).key if price_id else None

    account.stripe_subscription_id = sub_id
    account.status = status
    account.plan = plan_key
    account.seats = items[0].get("quantity", 1) if items else 1
    account.trial_ends_at = (
        datetime.fromtimestamp(obj.get("trial_end"), UTC) if obj.get("trial_end") else None
    )
    account.current_period_start = datetime.fromtimestamp(obj.get("current_period_start"), UTC)
    account.current_period_end = datetime.fromtimestamp(obj.get("current_period_end"), UTC)
    account.last_event_at = datetime.now(UTC)


def _handle_subscription_updated(db: Session, obj: dict) -> None:
    """Subscription changed: update status, plan, seats, period."""
    sub_id = obj.get("id")
    account = db.scalar(
        select(BillingAccount).where(BillingAccount.stripe_subscription_id == sub_id)
    )
    if account is None:
        logger.warning("subscription.updated for unknown subscription %s", sub_id)
        return

    account.status = obj.get("status")
    account.cancel_at_period_end = obj.get("cancel_at_period_end", False)

    items = obj.get("items", {}).get("data", [])
    if items:
        price_id = items[0].get("price", {}).get("id")
        plan_key = plans.plan_for_price(price_id).key if price_id else None
        account.plan = plan_key
        account.seats = items[0].get("quantity", 1)

    account.current_period_start = datetime.fromtimestamp(obj.get("current_period_start"), UTC)
    account.current_period_end = datetime.fromtimestamp(obj.get("current_period_end"), UTC)
    account.last_event_at = datetime.now(UTC)


def _handle_subscription_deleted(db: Session, obj: dict) -> None:
    """Subscription canceled: mark as canceled."""
    sub_id = obj.get("id")
    account = db.scalar(
        select(BillingAccount).where(BillingAccount.stripe_subscription_id == sub_id)
    )
    if account is None:
        logger.warning("subscription.deleted for unknown subscription %s", sub_id)
        return

    account.status = "canceled"
    account.last_event_at = datetime.now(UTC)
