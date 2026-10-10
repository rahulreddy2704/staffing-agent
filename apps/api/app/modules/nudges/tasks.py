"""Celery task for follow-up nudges. The body lives in engine.py. Only agencies with Recruitment
on are visited (the lookup skips the others; run_agency checks again)."""

import logging

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="nudges.evaluate")
def evaluate() -> dict[str, int]:
    """Celery beat, every 5 minutes: do every rule step that is due."""
    from app.modules.nudges import engine

    return engine.evaluate()
