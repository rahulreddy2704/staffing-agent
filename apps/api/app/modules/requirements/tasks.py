"""Celery tasks for requirements. They receive ids only; the bodies are in ingest.py and gate.py
(imported inside the task, because ingest.py enqueues this task)."""

import uuid

from app.workers.celery_app import celery_app


@celery_app.task(name="requirements.ingest_postings")
def ingest_postings(agency_id: str) -> int:
    """Turn the agency's raw postings that have no requirement yet into requirements, a batch
    at a time. Queues itself again while more are waiting and the last batch made progress
    (created a requirement, or screened postings out at the gate)."""
    from app.modules.requirements import ingest

    result = ingest.ingest_pending(uuid.UUID(agency_id))
    if result.remaining and (result.created or result.screened):
        ingest_postings.delay(agency_id)
    return result.created


@celery_app.task(name="requirements.gate_regate")
def gate_regate(agency_id: str) -> int:
    """BS8b: after a consultant joins the bench, release held postings the bench now fits."""
    from app.modules.requirements import gate

    return gate.regate(uuid.UUID(agency_id))


@celery_app.task(name="requirements.gate_purge")
def gate_purge() -> int:
    """Hourly (beat): clear held and bench-fit posting text past 72 hours; delete decision
    records past GATE_REJECT_TTL_DAYS."""
    from app.modules.requirements import gate

    return gate.purge_all()
