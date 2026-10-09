"""Celery tasks for pre-screens. They receive ids only; the body lives in links.py."""

import logging
import uuid

from app.modules.auth.access import recruitment_enabled_for
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="prescreen.send_link")
def send_link(agency_id: str, prescreen_id: str) -> None:
    from app.modules.prescreen import links

    if recruitment_enabled_for(uuid.UUID(agency_id)):
        links.send_link(uuid.UUID(agency_id), uuid.UUID(prescreen_id))
    else:
        logger.info("agency %s has Recruitment turned off; pre-screen link not sent", agency_id)
