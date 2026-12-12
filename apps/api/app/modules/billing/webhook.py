"""Stripe webhook handler: idempotent by event id, signature verified."""

import json
import logging
import uuid

from sqlalchemy import select

from app.core.alerts import security_alert
from app.core.config import get_settings
from app.core.tenancy import tenant_session
from app.modules.billing.models import BillingEvent
from app.modules.billing.webhook_events import handle_event
from app.modules.integrations.billing_provider import (
    InvalidSignatureError,
    verify_webhook_signature,
)

logger = logging.getLogger(__name__)


def handle_webhook(payload: bytes, header: str) -> None:
    """Verify signature, parse event, check idempotency, route to handler."""
    settings = get_settings()
    secret = settings.stripe_webhook_secret
    if not secret:
        raise ValueError("Webhook not configured")

    try:
        verify_webhook_signature(
            payload,
            header,
            secret.get_secret_value(),
            tolerance=settings.stripe_webhook_tolerance_seconds,
        )
    except InvalidSignatureError as exc:
        logger.warning("webhook signature invalid: %s", exc)
        security_alert(
            "stripe-signature",
            "Billing webhook with an invalid signature",
            f"A request to the Stripe webhook failed signature checking ({exc}). "
            "Someone may be posting forged billing events.",
        )
        raise ValueError(f"Invalid signature: {exc}") from exc

    try:
        event = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc}") from exc

    event_id = event.get("id")
    event_type = event.get("type")
    if not event_id or not event_type:
        raise ValueError("Missing event id or type")

    data = event.get("data", {})
    obj = data.get("object", {})

    agency_id_str = obj.get("metadata", {}).get("agency_id")
    if not agency_id_str:
        logger.info("webhook %s has no agency_id; skipping", event_id)
        return

    try:
        agency_id = uuid.UUID(agency_id_str)
    except ValueError as exc:
        raise ValueError(f"Invalid agency_id: {exc}") from exc

    with tenant_session(agency_id) as db:
        stmt = select(BillingEvent).where(BillingEvent.stripe_event_id == event_id)
        seen = db.scalar(stmt)
        if seen is not None:
            logger.info("webhook %s already handled; skipping", event_id)
            return

        row = BillingEvent(id=uuid.uuid4(), stripe_event_id=event_id, type=event_type)
        db.add(row)
        db.flush()

        try:
            handle_event(db, event_type, obj)
            row.applied = True
        except Exception:
            logger.exception("webhook %s (%s) handler failed", event_id, event_type)
            row.applied = False
            raise
        finally:
            db.commit()
