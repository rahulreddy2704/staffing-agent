"""Celery tasks for outreach. They receive ids only; the bodies live in delivery.py and
inbound.py (imported inside each task, because the service modules enqueue these tasks).

An agency with Recruitment turned off sends nothing: its held messages wait, and go out when
an owner turns Recruitment back on. Replies are still read, so an opt-out in words is recorded."""

import logging
import uuid

from app.modules.auth.access import recruitment_enabled_for
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="outreach.send_message")
def send_message(agency_id: str, message_id: str) -> None:
    from app.modules.outreach import delivery

    if recruitment_enabled_for(uuid.UUID(agency_id)):
        delivery.send_message(uuid.UUID(agency_id), uuid.UUID(message_id))
    else:
        logger.info("agency %s has Recruitment turned off; message %s held", agency_id, message_id)


@celery_app.task(name="outreach.classify_message")
def classify_message(agency_id: str, message_id: str) -> None:
    from app.modules.outreach import inbound

    # Not gated: reading a reply is what records "please stop texting me" written in words.
    inbound.classify_stored(uuid.UUID(agency_id), uuid.UUID(message_id))


@celery_app.task(name="outreach.dispatch_due")
def dispatch_due() -> None:
    from app.modules.outreach import delivery

    delivery.dispatch_due()
