"""Celery tasks for job orders. They receive ids only; the bodies live in pipeline.py (imported
inside the task, because the service modules enqueue these tasks)."""

import uuid

from app.workers.celery_app import celery_app

PARSE_MAX_RETRIES = 5


@celery_app.task(name="jobs.parse_job", bind=True, max_retries=PARSE_MAX_RETRIES)
def parse_job(self, agency_id: str, job_id: str) -> None:  # type: ignore[no-untyped-def]
    from app.modules.jobs import pipeline

    try:
        pipeline.process_job(uuid.UUID(agency_id), uuid.UUID(job_id))
    except pipeline.TransientJobParseError as exc:
        if self.request.retries >= self.max_retries:
            pipeline.mark_failed(uuid.UUID(agency_id), uuid.UUID(job_id), exc.user_message)
            return
        raise self.retry(exc=exc, countdown=min(600, 30 * 2**self.request.retries)) from None
