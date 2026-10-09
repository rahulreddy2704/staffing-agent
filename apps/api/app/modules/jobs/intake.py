"""Job orders by email: a message to jobs+<agency token>@INBOUND_EMAIL_DOMAIN becomes a draft
job, parsed like a pasted one. No HTTP here (the webhook is in router.py).

- The agency is found from the address token (lookup_inbound_address, a SECURITY DEFINER
  function); an unknown token is ignored without saying so.
- Anyone may email the address, so only drafts are created (a recruiter activates them),
  with a daily cap per agency, and the sender and SPF/DKIM results are recorded.
- The same Message-ID never creates two jobs (SendGrid retries deliveries it thinks failed).
- A PDF or Word attachment's text is added to the description (resume extraction is reused).
"""

import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.access import recruitment_enabled_for
from app.modules.candidates import extract
from app.modules.integrations.file_storage import get_file_storage
from app.modules.integrations.inbound_email import InboundEmail, recipient_token
from app.modules.jobs.models import JobIntakeEmail, JobOrder, JobSource, JobStatus, ParseStatus
from app.modules.jobs.schemas import MAX_JOB_TEXT
from app.modules.jobs.service import enqueue_parse

logger = logging.getLogger(__name__)


class IntakeOutcome(StrEnum):
    CREATED = "created"
    DUPLICATE = "duplicate"
    IGNORED = "ignored"  # not addressed to a known agency
    LIMITED = "limited"  # the agency's daily cap was reached
    EMPTY = "empty"  # nothing to parse


def _message_id(email: InboundEmail) -> str:
    if email.message_id:
        return email.message_id
    # Without a Message-ID, a digest of the content still catches a redelivery.
    digest = hashlib.sha256(
        "\n".join([email.from_email or "", email.subject or "", email.text[:5000]]).encode()
    ).hexdigest()
    return f"<sha256:{digest}>"


def attachment_text(email: InboundEmail) -> tuple[str, list[str]]:
    """Text of PDF and Word attachments (others are listed but not read)."""
    parts, names = [], []
    for attachment in email.attachments:
        names.append(extract.safe_filename(attachment.filename))
        try:
            checked = extract.check_resume_file(attachment.filename, attachment.data)
            text = extract.extract_text(attachment.data, checked.kind)
        except (extract.UnsupportedFileError, extract.ExtractionError):
            continue
        parts.append(f"--- Attachment: {checked.filename} ---\n{text}")
    return "\n\n".join(parts), names


def description(email: InboundEmail, attached: str) -> str:
    header = []
    if email.subject:
        header.append(f"Subject: {email.subject}")
    if email.from_email:
        sender = f"{email.from_name} <{email.from_email}>" if email.from_name else email.from_email
        header.append(f"From: {sender}")
    body = "\n\n".join(part for part in ("\n".join(header), email.text.strip(), attached) if part)
    return body[:MAX_JOB_TEXT]


def receive(email: InboundEmail) -> IntakeOutcome:
    settings = get_settings()
    token = recipient_token(email.recipients, settings.inbound_email_domain)
    found = cross_tenant_lookup("lookup_inbound_address", token) if token else None
    if found is None:
        logger.info("inbound email not addressed to a known agency; ignored")
        return IntakeOutcome.IGNORED
    agency_id: uuid.UUID = found.agency_id
    if not recruitment_enabled_for(agency_id):
        logger.info("agency %s has Recruitment turned off; inbound job email ignored", agency_id)
        return IntakeOutcome.IGNORED
    message_id = _message_id(email)
    now = datetime.now(UTC)

    with tenant_session(agency_id) as db:
        exists = db.scalar(select(JobIntakeEmail.id).where(JobIntakeEmail.message_id == message_id))
        if exists is not None:
            return IntakeOutcome.DUPLICATE
        today = db.scalar(
            select(func.count())
            .select_from(JobIntakeEmail)
            .where(JobIntakeEmail.created_at > now - timedelta(days=1))
        )
        if (today or 0) >= settings.inbound_daily_limit:
            logger.warning("agency %s reached the inbound email limit; message dropped", agency_id)
            return IntakeOutcome.LIMITED

        attached, attachment_names = attachment_text(email)
        text = description(email, attached)
        if len(email.text.strip()) + len(attached) < 20:
            return IntakeOutcome.EMPTY

        # The email's own Date starts the time-to-submit clock (never a future one).
        received_at = min(email.sent_at or now, now)
        job = JobOrder(
            id=uuid.uuid4(),
            source=JobSource.EMAIL,
            status=JobStatus.DRAFT,
            description_raw=text,
            parse_status=ParseStatus.QUEUED,
            received_at=received_at,
        )
        intake_id = uuid.uuid4()
        file_key = f"agencies/{agency_id}/intake/{intake_id}.json"
        get_file_storage().put(
            file_key, json.dumps(email.raw_fields, ensure_ascii=False).encode(), "application/json"
        )
        db.add(job)
        db.add(
            JobIntakeEmail(
                id=intake_id,
                job=job,
                message_id=message_id,
                from_email=(email.from_email or "")[:320] or None,
                from_name=(email.from_name or "")[:200] or None,
                subject=email.subject,
                spf=email.spf,
                dkim=email.dkim,
                attachment_names=attachment_names,
                file_key=file_key,
                received_at=received_at,
            )
        )
        log_activity(
            db,
            actor=Actor.system(),
            action="job.created",
            entity_type="job",
            entity_id=job.id,
            metadata={"via": "email", "from": email.from_email, "subject": email.subject},
        )
        enqueue_parse(db, agency_id, job.id)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()  # the same message, delivered twice at once
            return IntakeOutcome.DUPLICATE
    return IntakeOutcome.CREATED
