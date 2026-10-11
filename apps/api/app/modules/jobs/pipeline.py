"""The job order parse (runs in the worker). Same shape as resume parsing: read, call the LLM
outside any transaction, then save. Fields a recruiter edited are never overwritten, and a
parsed client name is linked to an existing client when one matches. A vendor requirement
(BS2) then gets its classifier terms back and a second look for duplicates.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.ai.llm import LLMError, LLMNotConfiguredError, LLMUnavailableError
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.clients import service as clients
from app.modules.jobs import parsing
from app.modules.jobs.models import JobKind, JobOrder, ParseStatus
from app.modules.requirements import service as requirements

logger = logging.getLogger(__name__)


class TransientJobParseError(Exception):
    """A temporary failure (AI unavailable). The task retries, then gives up."""

    def __init__(self, user_message: str) -> None:
        super().__init__(user_message)
        self.user_message = user_message


def mark_failed(agency_id: uuid.UUID, job_id: uuid.UUID, message: str) -> None:
    with tenant_session(agency_id) as db:
        job = db.scalar(select(JobOrder).where(JobOrder.id == job_id).with_for_update())
        if job is None or job.parse_status is not ParseStatus.QUEUED:
            return
        job.parse_status = ParseStatus.FAILED
        job.parse_error = message[:500]
        log_activity(
            db,
            actor=Actor.system(),
            action="job.parse_failed",
            entity_type="job",
            entity_id=job.id,
            metadata={"error": job.parse_error},
        )
        if job.kind is JobKind.EXTERNAL_REQUIREMENT:
            # The classifier's terms and the posting's title still match the bench.
            requirements.match_bench(db, job)
        db.commit()


def process_job(agency_id: uuid.UUID, job_id: uuid.UUID) -> None:
    """Parse one queued job order. Raises TransientJobParseError for failures worth retrying."""
    with tenant_session(agency_id) as db:
        job = db.get(JobOrder, job_id)
        if job is None or job.parse_status is not ParseStatus.QUEUED:
            logger.info("job %s is no longer queued for parsing; skipping", job_id)
            return
        text = job.description_raw or ""

    try:
        result = parsing.call_llm(text)
    except LLMUnavailableError:
        raise TransientJobParseError(
            "The AI service is busy. Try again in a few minutes."
        ) from None
    except parsing.JobParseError as exc:
        mark_failed(agency_id, job_id, str(exc))
        return
    except LLMNotConfiguredError:
        mark_failed(
            agency_id,
            job_id,
            "AI parsing isn't set up. Ask your administrator to set up AI parsing.",
        )
        return
    except LLMError as exc:
        logger.warning("job %s: parse failed: %s", job_id, type(exc).__name__)
        mark_failed(agency_id, job_id, "The AI couldn't parse this job order. Try again.")
        return
    save_parse(agency_id, job_id, result)


def save_parse(agency_id: uuid.UUID, job_id: uuid.UUID, result: parsing.JobParseResult) -> None:
    fields = parsing.job_fields(result.job)
    with tenant_session(agency_id) as db:
        job = db.scalar(select(JobOrder).where(JobOrder.id == job_id).with_for_update())
        if job is None or job.parse_status is not ParseStatus.QUEUED:
            return  # another run got here first
        locked = set(job.edited_fields or [])
        for name, value in fields.items():
            if name in locked:
                continue
            if name == "openings" and value is None:
                value = 1
            setattr(job, name, value)
        matched = None
        if "client_id" not in locked and job.client_id is None and result.job.client_name:
            matched = clients.find_by_name(db, result.job.client_name)
            if matched is not None:
                job.client_id = matched.id
        job.parsed_json = result.job.model_dump(mode="json") | {"_dropped": result.dropped}
        job.prompt_id = result.prompt_id
        job.model = result.model
        job.parsed_at = datetime.now(UTC)
        job.parse_status = ParseStatus.PARSED
        job.parse_error = None
        if job.kind is JobKind.EXTERNAL_REQUIREMENT:
            requirements.after_parse(db, job)
        log_activity(
            db,
            actor=Actor.ai(),
            action="job.parsed",
            entity_type="job",
            entity_id=job.id,
            metadata={
                "prompt": result.prompt_id,
                "dropped": result.dropped,
                "client_matched": matched is not None,
                "kept_edits": sorted(locked & set(fields)),
            },
        )
        db.commit()
