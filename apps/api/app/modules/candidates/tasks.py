"""Celery tasks for candidates. Each receives ids only and opens its own tenant session.

The task bodies live in the service modules; they are imported inside each task because
those modules enqueue these tasks (the import would otherwise be circular).
"""

import logging
import uuid

from app.ai.embeddings import EmbeddingsUnavailableError
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

PARSE_MAX_RETRIES = 5


@celery_app.task(name="candidates.parse_resume", bind=True, max_retries=PARSE_MAX_RETRIES)
def parse_resume(self, agency_id: str, resume_id: str) -> None:  # type: ignore[no-untyped-def]
    from app.modules.candidates import resumes

    try:
        resumes.process_resume(uuid.UUID(agency_id), uuid.UUID(resume_id))
    except resumes.TransientParseError as exc:
        if self.request.retries >= self.max_retries:
            resumes.mark_failed(uuid.UUID(agency_id), uuid.UUID(resume_id), exc.user_message)
            return
        raise self.retry(exc=exc, countdown=min(600, 30 * 2**self.request.retries)) from None


# Voyage's rate limits are per minute: back off 15, 30, 60, 120 and 240 seconds (with jitter),
# not the default 1-16, which would spend every retry inside one limit window.
@celery_app.task(
    name="candidates.embed_candidates",
    autoretry_for=(EmbeddingsUnavailableError,),
    retry_backoff=15,
    max_retries=5,
)
def embed_candidates(agency_id: str, candidate_ids: list[str]) -> None:
    from app.modules.candidates import embedding

    embedding.embed_candidates(uuid.UUID(agency_id), [uuid.UUID(c) for c in candidate_ids])


@celery_app.task(name="candidates.run_csv_import")
def run_csv_import(agency_id: str, import_id: str) -> None:
    from app.modules.candidates import imports

    imports.run_csv_import(uuid.UUID(agency_id), uuid.UUID(import_id))
