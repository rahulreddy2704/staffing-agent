"""Celery tasks for submissions. They receive ids only; the body lives in sending.py (imported
inside the task, because the service modules enqueue these tasks)."""

import uuid

from app.workers.celery_app import celery_app

SEND_MAX_RETRIES = 3  # four attempts in all (sending.MAX_ATTEMPTS)


@celery_app.task(name="submissions.send_vendor_email", bind=True, max_retries=SEND_MAX_RETRIES)
def send_vendor_email(self, agency_id: str, email_id: str) -> None:  # type: ignore[no-untyped-def]
    from app.modules.submissions import sending

    try:
        sending.send_queued_email(
            uuid.UUID(agency_id), uuid.UUID(email_id), attempt=self.request.retries
        )
    except sending.TransientSendError as exc:
        raise self.retry(exc=exc, countdown=min(600, 30 * 2**self.request.retries)) from None
