"""Celery tasks for outreach. They receive ids only; the bodies live in delivery.py and
inbound.py (imported inside each task, because the service modules enqueue these tasks)."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="outreach.send_message")
def send_message(agency_id: str, message_id: str) -> None:
    from app.modules.outreach import delivery

    delivery.send_message(uuid.UUID(agency_id), uuid.UUID(message_id))


@celery_app.task(name="outreach.classify_message")
def classify_message(agency_id: str, message_id: str) -> None:
    from app.modules.outreach import inbound

    inbound.classify_stored(uuid.UUID(agency_id), uuid.UUID(message_id))


@celery_app.task(name="outreach.dispatch_due")
def dispatch_due() -> None:
    from app.modules.outreach import delivery

    delivery.dispatch_due()
