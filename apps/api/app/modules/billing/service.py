"""Billing operations: the overview, seat accounting, checkout, the customer portal and seat
changes. The webhook (billing/webhook.py) is what updates the subscription. No HTTP here."""

import logging
import uuid
from datetime import UTC, datetime
from typing import NoReturn

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, DomainError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency, Invite, User
from app.modules.billing import plans, state, usage
from app.modules.billing.models import BillingAccount
from app.modules.integrations.billing_provider import (
    BillingProvider,
    CheckoutRequest,
    get_billing_provider,
)
from app.modules.integrations.errors import IntegrationError, ServiceUnavailableError

logger = logging.getLogger(__name__)

MAX_SEATS = 500
MIN_TRIAL_LEFT_FOR_STRIPE = 2  # days: Stripe needs a trial end at least 48 hours away


class PlanLimitError(DomainError):
    """The plan doesn't allow it (no free seat, no active subscription)."""

    status_code = 402


class BillingUnavailableError(DomainError):
    status_code = 502


def _now() -> datetime:
    return datetime.now(UTC)


def seats_in_use(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User).where(User.is_active.is_(True))) or 0


def open_invites(db: Session) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Invite)
            .where(
                Invite.accepted_at.is_(None),
                Invite.revoked_at.is_(None),
                Invite.expires_at > _now(),
            )
        )
        or 0
    )


def ensure_seat_available(db: Session, *, invite: bool) -> None:
    """Refuse when adding one more active person would pass the plan's seats. An invite holds
    a seat until it's accepted, revoked or expires, so inviting counts the open invites and
    accepting one (which already holds its seat) doesn't."""
    current = state.current(db)
    if current.seats is None:
        return
    active = seats_in_use(db)
    reserved = open_invites(db) if invite else 0
    if active + reserved + 1 <= current.seats:
        return
    if not current.entitled:
        what = (
            "Your trial has ended"
            if current.status == "trial_expired"
            else "Your plan is not active"
        )
        raise PlanLimitError(
            f"{what}. An owner can choose a plan on the Billing page to add people."
        )
    held = f", {reserved} invited" if reserved else ""
    raise PlanLimitError(
        f"All {current.seats} seats on your {current.label} plan are in use ({active} active"
        f"{held}). An owner can add seats on the Billing page."
    )


def _provider() -> BillingProvider:
    provider = get_billing_provider()
    if provider is None:
        raise ConflictError("Billing isn't set up for this deployment.")
    return provider


def _provider_error(exc: IntegrationError) -> NoReturn:
    logger.warning("billing provider error: %s", exc.message)
    if isinstance(exc, ServiceUnavailableError):
        raise BillingUnavailableError("Stripe couldn't be reached. Try again in a moment.") from exc
    raise BillingUnavailableError(exc.message) from exc


def _locked_agency(db: Session) -> Agency:
    agency = db.scalar(select(Agency).with_for_update())
    assert agency is not None  # a tenant session only sees its own agency
    return agency


def _account(db: Session, *, create: bool) -> BillingAccount | None:
    account = state.account_of(db)
    if account is None and create:
        account = BillingAccount(id=uuid.uuid4())
        db.add(account)
        db.flush()
    return account


def start_checkout(tenant: TenantContext, plan_key: str, seats: int) -> str:
    """The Stripe Checkout URL for a new subscription. The webhook records the result."""
    db = tenant.db
    provider = _provider()
    plan = plans.plan_by_key(plan_key)
    price = plans.price_id(plan) if plan else None
    if plan is None or price is None:
        raise ConflictError("That plan isn't available.")
    agency = _locked_agency(db)
    current = state.current(db)
    if current.mode == "subscribed":
        raise ConflictError(
            "Your agency already has a subscription. Use Manage billing to change it."
        )
    active = seats_in_use(db)
    if not 1 <= seats <= MAX_SEATS or seats < active:
        raise ConflictError(
            f"Choose between {max(active, 1)} and {MAX_SEATS} seats: {active} "
            f"{'person is' if active == 1 else 'people are'} active."
        )
    account = _account(db, create=True)
    assert account is not None
    try:
        if account.stripe_customer_id is None:
            owner = db.get(User, tenant.user_id)
            assert owner is not None
            account.stripe_customer_id = provider.create_customer(
                agency_id=agency.id, name=agency.name, email=owner.email
            )
            log_activity(
                db,
                actor=tenant.actor,
                action="billing.customer_created",
                entity_type="billing_account",
                entity_id=account.id,
            )
            db.commit()  # keep the customer even if the checkout page can't be made
        trial_end = None
        if current.mode == "trial" and current.trial_ends_at is not None:
            left = current.trial_ends_at - _now()
            trial_end = current.trial_ends_at if left.days >= MIN_TRIAL_LEFT_FOR_STRIPE else None
        base = f"{get_settings().web_app_url.rstrip('/')}/settings/billing"
        url = provider.create_checkout_session(
            CheckoutRequest(
                agency_id=agency.id,
                customer_id=account.stripe_customer_id,
                price_id=price,
                seats=seats,
                success_url=f"{base}?checkout=success",
                cancel_url=f"{base}?checkout=canceled",
                trial_end=trial_end,
            )
        )
    except IntegrationError as exc:
        db.rollback()
        _provider_error(exc)
    log_activity(
        db,
        actor=tenant.actor,
        action="billing.checkout_started",
        entity_type="billing_account",
        entity_id=account.id,
        metadata={"plan": plan.key, "seats": seats},
    )
    db.commit()
    return url


def open_portal(tenant: TenantContext) -> str:
    """The Stripe Customer Portal URL, where payment methods, invoices and the plan change."""
    db = tenant.db
    provider = _provider()
    account = state.account_of(db)
    if account is None or account.stripe_customer_id is None:
        raise ConflictError("Start a subscription first; there's nothing to manage yet.")
    try:
        url = provider.create_portal_session(
            customer_id=account.stripe_customer_id,
            return_url=f"{get_settings().web_app_url.rstrip('/')}/settings/billing",
        )
    except IntegrationError as exc:
        _provider_error(exc)
    log_activity(
        db,
        actor=tenant.actor,
        action="billing.portal_opened",
        entity_type="billing_account",
        entity_id=account.id,
    )
    db.commit()
    return url


def change_seats(tenant: TenantContext, seats: int) -> None:
    """Ask Stripe for a new seat count. It shows on the Billing page when Stripe's webhook
    reports it; fewer seats than active people is refused."""
    db = tenant.db
    provider = _provider()
    account = state.account_of(db)
    current = state.current(db)
    if account is None or account.stripe_subscription_id is None or current.mode != "subscribed":
        raise ConflictError("Subscribe to a plan first.")
    active = seats_in_use(db)
    if not 1 <= seats <= MAX_SEATS:
        raise ConflictError(f"Choose between 1 and {MAX_SEATS} seats.")
    if seats < active:
        raise ConflictError(
            f"{active} people are active. Deactivate {active - seats} on the Team page first."
        )
    if seats == current.seats:
        return
    try:
        provider.set_seats(subscription_id=account.stripe_subscription_id, seats=seats)
    except IntegrationError as exc:
        _provider_error(exc)
    log_activity(
        db,
        actor=tenant.actor,
        action="billing.seats_change_requested",
        entity_type="billing_account",
        entity_id=account.id,
        metadata={"from": current.seats, "to": seats},
    )
    db.commit()


def overview(tenant: TenantContext) -> dict[str, object]:
    """Everything the Billing page shows. Open to every role; only owners get the buttons."""
    db = tenant.db
    current = state.current(db)
    account = state.account_of(db)
    return {
        "billing_enabled": state.billing_enabled(),
        "mode": current.mode,
        "plan": current.plan,
        "plan_label": current.label,
        "status": current.status,
        "seats_total": current.seats,
        "seats_used": seats_in_use(db),
        "seats_invited": open_invites(db),
        "trial_ends_at": current.trial_ends_at,
        "period_end": current.period_end,
        "cancel_at_period_end": current.cancel_at_period_end,
        "has_customer": bool(account and account.stripe_customer_id),
        "meters": usage.meters(db),
        "plans": plans.available() if state.billing_enabled() else [],
        "can_manage": tenant.role.value == "owner",
    }
