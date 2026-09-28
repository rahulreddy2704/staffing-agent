"""Celery tasks for matching. They receive ids only; the body lives in pipeline.py (imported
inside the task, because the service modules enqueue these tasks)."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="matching.run_matching")
def run_matching(agency_id: str, run_id: str) -> None:
    from app.modules.matching import pipeline

    pipeline.run_safely(uuid.UUID(agency_id), uuid.UUID(run_id))
