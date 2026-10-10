"""Billing tasks: send usage warnings."""

from app.workers.celery_app import celery_app


@celery_app.task(name="billing.send_usage_warning", bind=True, ignore_result=True)
def send_usage_warning(self, agency_id: str, metric: str, period_start: str) -> None:
    """Email owners when usage reaches 80% of limit. Called once per metric per period."""
    # Placeholder: implement via email_sender when onboarding is complete.
    pass
