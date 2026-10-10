"""Celery tasks for analytics (C7). The body lives in digest.py."""

from app.modules.integrations.email_sender import EmailDeliveryError
from app.workers.celery_app import celery_app


@celery_app.task(
    name="analytics.weekly_digest",
    autoretry_for=(EmailDeliveryError,),
    retry_backoff=True,
    max_retries=5,
)
def weekly_digest() -> int:
    """Celery beat, Monday mornings: last week's recruiting numbers to each agency's owners. A
    temporary mail failure retries; owners already mailed this week are skipped."""
    from app.modules.analytics import digest

    return digest.send_all()
