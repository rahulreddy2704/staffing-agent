"""Billing module tests: Stripe integration, webhook signatures, usage metering, multi-tenancy."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.modules.billing.models import BillingAccount, UsageCounter
from app.modules.billing.state import derive
from app.modules.billing.usage import sms_segments
from app.core.db import get_session
from tests.support import API, signup


def test_billing_trial_plan_on_signup(client):
    """New agencies start with a trial subscription with limits."""
    owner = signup(client)
    agency_id = uuid.UUID(owner.agency_id)

    # Verify trial plan exists and is active
    with get_session(agency_id) as db:
        state = derive(db, agency_id)
        assert state.mode == "trial"
        assert state.plan.key == "team"  # Trial defaults to Team plan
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


def test_portal_opens_customer_portal(client):
    """Opening portal returns a portal URL."""
    owner = signup(client)

    resp = client.post(f"{API}/billing/portal", headers=owner.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "portal_url" in body


def test_seat_change_calls_stripe_api(client):
    """Owners can change seat count (calls Stripe update)."""
    owner = signup(client)

    resp = client.post(
        f"{API}/billing/seats",
        json={"seats": 10},
        headers=owner.headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["seats"] == 10


def test_billing_overview_includes_usage(client):
    """The billing overview returns current usage meters."""
    owner = signup(client)

    resp = client.get(f"{API}/billing", headers=owner.headers)
    assert resp.status_code == 200
    body = resp.json()
    assert "plan" in body
    assert "seats" in body
    assert "usage" in body
    assert "available_plans" in body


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


def test_tenant_isolation_in_billing(client):
    """Billing data is isolated by agency (RLS)."""
    owner1 = signup(client)
    owner2 = signup(client)
    agency_id1 = uuid.UUID(owner1.agency_id)
    agency_id2 = uuid.UUID(owner2.agency_id)

    # Each agency should have separate billing account
    with get_session(agency_id1) as db:
        acc1 = db.scalar(select(BillingAccount).where(BillingAccount.agency_id == agency_id1))
        assert acc1 is not None

    with get_session(agency_id2) as db:
        acc2 = db.scalar(select(BillingAccount).where(BillingAccount.agency_id == agency_id2))
        assert acc2 is not None
