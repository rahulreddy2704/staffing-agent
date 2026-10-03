"""Celery tasks for pre-screens. They receive ids only; the body lives in links.py."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="prescreen.send_link")
def send_link(agency_id: str, prescreen_id: str) -> None:
    from app.modules.prescreen import links

    links.send_link(uuid.UUID(agency_id), uuid.UUID(prescreen_id))
