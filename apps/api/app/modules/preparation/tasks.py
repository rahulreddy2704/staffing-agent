"""Celery tasks for preparation. They receive ids only; the body lives in service.py (imported
inside the task, because the service enqueues this task)."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="preparation.tailor_resume")
def tailor_resume(agency_id: str, tailored_resume_id: str) -> None:
    from app.modules.preparation import service

    service.run_tailoring(uuid.UUID(agency_id), uuid.UUID(tailored_resume_id))
