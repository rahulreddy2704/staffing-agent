"""Celery tasks for hotlists. They receive ids only; the bodies live in pipeline.py and
service.py (imported inside the task, because the service modules enqueue these tasks)."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="hotlists.generate")
def generate(agency_id: str, batch_id: str) -> None:
    from app.modules.hotlists import pipeline

    pipeline.run_safely(uuid.UUID(agency_id), uuid.UUID(batch_id))


@celery_app.task(name="hotlists.daily")
def daily() -> int:
    """Celery beat, every morning: a batch for every agency with a bench to market."""
    from app.modules.hotlists import service

    return service.queue_daily()
