"""Celery tasks for requirement sources. They receive ids only; the bodies are in runner.py
(imported inside the task, because the service module enqueues these tasks)."""

import uuid

from app.workers.celery_app import celery_app

# Ten searches at the providers' four-minute limit each still finish well inside this.
RUN_TIME_LIMIT = 60 * 60


@celery_app.task(name="sources.dispatch_due")
def dispatch_due() -> None:
    from app.modules.sources import runner

    runner.dispatch_due()


@celery_app.task(name="sources.run_source", time_limit=RUN_TIME_LIMIT)
def run_source(
    agency_id: str, source_id: str, trigger: str, requested_by: str | None = None
) -> str:
    from app.modules.sources import runner
    from app.modules.sources.models import RunTrigger

    outcome = runner.run_source(
        uuid.UUID(agency_id),
        uuid.UUID(source_id),
        trigger=RunTrigger(trigger),
        requested_by=uuid.UUID(requested_by) if requested_by else None,
    )
    return outcome.value
