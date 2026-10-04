"""Vendor emails: queued by the recruiter, sent from their own mailbox by a Celery task.

The task checks everything again right before sending (still ready, rule 18, mailbox still
connected) while holding the candidate lock, sends, and then marks the submission applied in
the same transaction. A temporary failure (server unreachable) is retried with backoff and the
same Message-ID; anything else fails the email with a reason the recruiter can act on, and the
submission stays ready so they can fix it and send again.
"""

import logging
import uuid
from datetime import UTC, datetime
from email.utils import make_msgid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext, tenant_session
from app.events.actor import Actor
from app.modules.integrations import smtp_sender
from app.modules.integrations.errors import (
    CredentialsRejectedError,
    RequestRejectedError,
    ServiceUnavailableError,
)
from app.modules.jobs.models import JobOrder
from app.modules.mailboxes.service import get_mailbox, smtp_config
from app.modules.submissions import prepared, service
from app.modules.submissions.duplicates import find_duplicate
from app.modules.submissions.models import (
    UNSENT_STATUSES,
    AppliedVia,
    EmailStatus,
    Submission,
    SubmissionEmail,
    SubmissionStatus,
)
from app.modules.submissions.schemas import EmailSendIn

MAX_ATTEMPTS = 4
ATTACHMENT_FAILED = "The resume couldn't be attached. Try sending again."

logger = logging.getLogger(__name__)


class TransientSendError(Exception):
    """The mail server couldn't be reached. The task retries."""


def _now() -> datetime:
    return datetime.now(UTC)


def _enqueue(db: Session, agency_id: uuid.UUID, email_id: uuid.UUID) -> None:
    from app.modules.submissions.tasks import send_vendor_email

    args = (str(agency_id), str(email_id))
    run_after_commit(db, lambda: send_vendor_email.delay(*args))


def queue_email(
    tenant: TenantContext,
    submission_id: uuid.UUID,
    data: EmailSendIn,
    *,
    approved_submittal: bool = False,
) -> Submission:
    """Queue the vendor email the recruiter reviewed. It's sent from their mailbox.

    C6 queues an approved client submittal the same way (`approved_submittal`); its
    attachment is the pack's resume."""
    db = tenant.db
    submission = service.get(db, submission_id)
    candidate = service.lock_candidate(db, submission.candidate_id)
    submission = db.scalar(
        select(Submission)
        .where(Submission.id == submission_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert submission is not None
    sendable = SubmissionStatus.PENDING_APPROVAL if approved_submittal else SubmissionStatus.READY
    if submission.status != sendable:
        if submission.status == SubmissionStatus.PENDING_APPROVAL:
            raise DomainError("This submittal needs approval before it's sent.")
        raise DomainError("This submission has already gone out or was withdrawn.")
    mailbox = get_mailbox(db, tenant.user_id)
    if mailbox is None:
        raise DomainError("Connect your mailbox in Settings → Mailbox before emailing vendors.")
    pending = db.scalar(
        select(SubmissionEmail.id).where(
            SubmissionEmail.submission_id == submission.id,
            SubmissionEmail.status == EmailStatus.QUEUED,
        )
    )
    if pending is not None:
        raise ConflictError("This email is already being sent.")
    duplicate = find_duplicate(
        db,
        candidate_id=submission.candidate_id,
        end_client=submission.end_client,
        job_id=submission.job_id,
        within_days=submission.duplicate_window_days,
        exclude_id=submission.id,
    )
    if duplicate is not None:
        raise ConflictError(service.duplicate_message(candidate, duplicate))
    if not approved_submittal and (
        prepared.resume_summary(
            db, candidate_id=candidate.id, tailored_resume_id=submission.tailored_resume_id
        )
        is None
    ):
        raise DomainError("This consultant has no resume on file. Upload one first.")

    domain = mailbox.from_email.rpartition("@")[2] or None
    email = SubmissionEmail(
        submission=submission,
        sender_user_id=tenant.user_id,
        to_email=str(data.to),
        cc_email=str(data.cc) if data.cc else None,
        subject=data.subject,
        body=data.body,
        message_id=make_msgid(domain=domain),
    )
    db.add(email)
    submission.vendor_contact_email = str(data.to)
    db.flush()
    service.log(db, tenant.actor, submission, "submission.email_queued", to=email.to_email)
    _enqueue(db, tenant.agency_id, email.id)
    db.commit()
    return service.get(db, submission.id)


def _fail(
    db: Session, email: SubmissionEmail, submission: Submission, message: str, attempt: int
) -> None:
    email.status, email.error, email.attempts = EmailStatus.FAILED, message[:1000], attempt + 1
    service.log(
        db,
        Actor.user(email.sender_user_id),
        submission,
        "submission.email_failed",
        to=email.to_email,
        error=email.error,
    )
    db.commit()


def _fail_again(agency_id: uuid.UUID, email_id: uuid.UUID, attempt: int) -> None:
    """Fail the email in a fresh session, after an unexpected error spoiled the first one."""
    with tenant_session(agency_id) as db:
        email = db.scalar(
            select(SubmissionEmail).where(SubmissionEmail.id == email_id).with_for_update()
        )
        submission = db.get(Submission, email.submission_id) if email is not None else None
        if email is not None and submission is not None and email.status == EmailStatus.QUEUED:
            _fail(db, email, submission, ATTACHMENT_FAILED, attempt)


def send_queued_email(agency_id: uuid.UUID, email_id: uuid.UUID, *, attempt: int = 0) -> None:
    """Send one queued vendor email (the Celery task's body). Raises TransientSendError when
    the mail server can't be reached and attempts remain."""
    with tenant_session(agency_id) as db:
        queued = db.get(SubmissionEmail, email_id)
        if queued is None or queued.status != EmailStatus.QUEUED:
            return
        found = db.get(Submission, queued.submission_id)
        if found is None:
            return
        # Lock order everywhere: candidate, then submission, then email.
        candidate = service.lock_candidate(db, found.candidate_id)
        submission = db.scalar(
            select(Submission)
            .where(Submission.id == found.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        email = db.scalar(
            select(SubmissionEmail)
            .where(SubmissionEmail.id == email_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if submission is None or email is None or email.status != EmailStatus.QUEUED:
            return
        if submission.status not in UNSENT_STATUSES:
            return _fail(db, email, submission, "The submission already went out.", attempt)
        duplicate = find_duplicate(
            db,
            candidate_id=submission.candidate_id,
            end_client=submission.end_client,
            job_id=submission.job_id,
            within_days=submission.duplicate_window_days,
            exclude_id=submission.id,
        )
        if duplicate is not None:
            message = service.duplicate_message(candidate, duplicate)
            return _fail(db, email, submission, message, attempt)
        mailbox = get_mailbox(db, email.sender_user_id)
        if mailbox is None:
            return _fail(db, email, submission, "Your mailbox was disconnected.", attempt)
        try:
            config = smtp_config(mailbox)
            submittal = submission.status == SubmissionStatus.PENDING_APPROVAL
            if submittal:
                # C6: only an approved pack goes out, with its client-ready resume, and only
                # while the candidate and job can still be submitted.
                job = db.get(JobOrder, submission.job_id)
                if job is None:
                    raise NotFoundError("Job not found.")
                service.check_can_apply(candidate, job)
                resume = prepared.submittal_file(db, submission.id)
            else:
                resume = prepared.resume_file(
                    db, candidate_id=candidate.id, tailored_resume_id=submission.tailored_resume_id
                )
        except (DomainError, NotFoundError, ConflictError) as exc:
            return _fail(db, email, submission, exc.message, attempt)
        except Exception:
            # Anything else (rendering the resume, reading storage) must not leave the email
            # queued forever: queued blocks every change to the submission. Fail it so the
            # recruiter can fix it and send again.
            logger.exception("vendor email %s: preparing the attachment failed", email_id)
            db.rollback()
            return _fail_again(agency_id, email_id, attempt)

        outgoing = smtp_sender.OutgoingEmail(
            from_email=mailbox.from_email,
            from_name=mailbox.from_name,
            to=email.to_email,
            cc=email.cc_email,
            subject=email.subject,
            text=email.body,
            message_id=email.message_id,
            attachments=(
                smtp_sender.Attachment(resume.filename, resume.content_type, resume.data),
            ),
        )
        try:
            smtp_sender.get_smtp_transport().send(config, outgoing)
        except ServiceUnavailableError as exc:
            if attempt + 1 < MAX_ATTEMPTS:
                db.rollback()
                raise TransientSendError(exc.message) from None
            mailbox.last_error = exc.message[:1000]
            return _fail(db, email, submission, exc.message, attempt)
        except (CredentialsRejectedError, RequestRejectedError) as exc:
            mailbox.last_error = exc.message[:1000]
            return _fail(db, email, submission, exc.message, attempt)

        now = _now()
        email.status, email.sent_at, email.error = EmailStatus.SENT, now, None
        email.attempts = attempt + 1
        email.resume_kind, email.attachment_name = resume.kind, resume.filename[:255]
        mailbox.last_used_at, mailbox.verified_at, mailbox.last_error = now, now, None
        actor = Actor.user(email.sender_user_id)
        service.log(db, actor, submission, "submission.email_sent", to=email.to_email)
        service.mark_applied(
            db,
            submission,
            actor=actor,
            user_id=email.sender_user_id,
            via=AppliedVia.EMAIL,
            approved_submittal=submittal,
        )
        db.commit()
