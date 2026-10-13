"""Celery tasks for retention (the body lives in sweep.py)."""

from app.workers.celery_app import celery_app


@celery_app.task(name="retention.sweep")
def sweep() -> int:
    """Celery beat, daily: anonymise inactive candidates for every agency."""
    from app.modules.retention import sweep as sweeps

    return sweeps.sweep_all()
