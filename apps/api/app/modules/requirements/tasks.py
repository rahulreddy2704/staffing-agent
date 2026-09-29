"""Celery tasks for requirements. They receive ids only; the bodies are in ingest.py
(imported inside the task, because ingest.py enqueues this task)."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="requirements.ingest_postings")
def ingest_postings(agency_id: str) -> int:
    """Turn the agency's raw postings that have no requirement yet into requirements, a batch
    at a time. Queues itself again while more are waiting and the last batch made progress."""
    from app.modules.requirements import ingest

    result = ingest.ingest_pending(uuid.UUID(agency_id))
    if result.remaining and result.created:
        ingest_postings.delay(agency_id)
    return result.created
