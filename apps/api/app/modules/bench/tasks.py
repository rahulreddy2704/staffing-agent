"""Celery tasks for the bench (BS6). The body lives in digest.py."""

from app.workers.celery_app import celery_app


@celery_app.task(name="bench.weekly_digest")
def weekly_digest() -> int:
    """Celery beat, Monday mornings: last week's numbers to each agency's owners."""
    from app.modules.bench import digest

    return digest.send_all()
