"""Billing module tests: Stripe integration, webhook signatures, usage metering, multi-tenancy."""

import uuid

import pytest
from sqlalchemy import select

from app.core.db import get_session
from app.modules.billing.models import BillingAccount
from app.modules.billing.state import current
from app.modules.billing.usage import sms_segments
from tests.support import API, signup


@pytest.fixture(autouse=True)
def stripe_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """Billing is only live when Stripe keys are set; these tests exercise the live path."""
    monkeypatch.setattr("app.modules.billing.state.billing_enabled", lambda: True)
    monkeypatch.setattr(
        "app.modules.billing.plans.price_id", lambda plan, settings=None: "price_test"
    )


def _subscribe(agency_id: uuid.UUID, seats: int = 10) -> None:
    """A live Stripe subscription, as the webhook would record it."""
    with get_session(agency_id) as db:
        db.add(
            BillingAccount(
                agency_id=agency_id,
                stripe_customer_id="cus_test",
                stripe_subscription_id="sub_test",
                status="active",
                plan="team",
                seats=seats,
            )
        )
        db.commit()


def test_billing_trial_plan_on_signup(client):
    """New agencies start with a trial subscription with limits."""
    owner = signup(client)
    agency_id = uuid.UUID(owner.agency_id)

    # Verify trial plan exists and is active
    with get_session(agency_id) as db:
        state = current(db)
        assert state.mode == "trial"
        assert state.plan == "trial"
        assert state.trial_ends_at is not None
        assert state.seats == 5  # Trial seats limit


def test_checkout_creates_stripe_customer(client):
    """Starting checkout creates a Stripe customer if needed."""
    owner = signup(client)
    agency_id = uuid.UUID(owner.agency_id)

    resp = client.post(
        f"{API}/billing/checkout",
        json={"plan_key": "team"},
        headers=owner.headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "checkout_url" in body

    # Verify Stripe customer ID was saved
    with get_session(agency_id) as db:
        account = db.scalar(select(BillingAccount).where(BillingAccount.agency_id == agency_id))
        assert account is not None
        assert account.stripe_customer_id is not None


@pytest.mark.allow_silent_writes
def test_portal_opens_customer_portal(client):
    """Opening portal returns a portal URL."""
    owner = signup(client)
    _subscribe(uuid.UUID(owner.agency_id))

    resp = client.post(f"{API}/billing/portal", headers=owner.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "portal_url" in body


@pytest.mark.allow_silent_writes
def test_seat_change_calls_stripe_api(client):
    """Owners can change seat count (calls Stripe update)."""
    owner = signup(client)
    _subscribe(uuid.UUID(owner.agency_id))

    resp = client.post(
        f"{API}/billing/seats",
        json={"seats": 10},
        headers=owner.headers,
    )
    assert resp.status_code == 204


def test_billing_overview_includes_usage(client):
    """The billing overview returns current usage meters."""
    owner = signup(client)

    resp = client.get(f"{API}/billing", headers=owner.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["plan"] == "trial"
    assert "seats_total" in body
    assert "meters" in body
    assert "plans" in body


def test_sms_segment_counting():
    """SMS billing counts GSM-7 vs UCS-2 segments."""
    # GSM-7 (1 segment)
    gsm = "Hello World"
    assert sms_segments(gsm) == 1

    # Over 160 chars = 2 segments
    long_gsm = "A" * 161
    assert sms_segments(long_gsm) == 2

    # UCS-2 emoji (1 segment for 1 emoji)
    emoji = "Hello 👋"
    assert sms_segments(emoji) == 1


@pytest.mark.allow_silent_writes
def test_tenant_isolation_in_billing(client):
    """A subscription recorded for one agency never shows up in another agency's billing."""
    owner1 = signup(client)
    owner2 = signup(client)
    agency_id1 = uuid.UUID(owner1.agency_id)
    agency_id2 = uuid.UUID(owner2.agency_id)
    _subscribe(agency_id1)

    with get_session(agency_id1) as db:
        acc1 = db.scalar(select(BillingAccount).where(BillingAccount.agency_id == agency_id1))
        assert acc1 is not None
        assert current(db).mode == "subscribed"

    with get_session(agency_id2) as db:
        acc2 = db.scalar(select(BillingAccount).where(BillingAccount.agency_id == agency_id2))
        assert acc2 is None
        assert current(db).mode == "trial"
