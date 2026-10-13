"""Doing an interview's outstanding work in the background (the Celery task body).

process() looks at one interview, under its row lock (SKIP LOCKED: someone else already is),
and does what is owed, in this order:

1. Calendar: create, update or cancel the event for the current `sequence` through the
   recruiter's provider, which invites the client contact (and, for the built-in provider,
   emails the .ics to the recruiter too). If a connected calendar fails, the .ics provider
   stands in, so the invite still goes out; the failure stays on the interview.
2. Reminders that are due now (reminders.py).
3. Queued emails to the recruiter and client contact.

Everything is idempotent, so the dispatcher can run it again for an interview whose task was
lost. It holds the row lock across the provider's HTTP calls (seconds), the same trade pre-screen
answers make: a reschedule of this one interview waits, nothing else does.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import run_after_commit
from app.core.tenancy import cross_tenant_lookup_all, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import User
from app.modules.candidates.models import Candidate
from app.modules.integrations.email_sender import EmailDeliveryError, EmailRejectedError
from app.modules.integrations.errors import IntegrationError
from app.modules.jobs.models import JobOrder
from app.modules.scheduling import clock, connections, formatting, notices, reminders
from app.modules.scheduling.models import (
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewStatus,
    NoticeKind,
    NoticeStatus,
    Party,
)
from app.modules.scheduling.providers.base import (
    Attendee,
    CalendarError,
    CalendarProvider,
    EventSpec,
    ProviderEvent,
)

logger = logging.getLogger(__name__)
DISPATCH_LIMIT = 100


def enqueue(db: Session, agency_id: uuid.UUID, interview_id: uuid.UUID) -> None:
    from app.modules.scheduling.tasks import process_interview

    args = (str(agency_id), str(interview_id))
    run_after_commit(db, lambda: process_interview.delay(*args))


def enqueue_other_times(db: Session, agency_id: uuid.UUID, offer_id: uuid.UUID) -> None:
    from app.modules.scheduling.tasks import alert_other_times

    args = (str(agency_id), str(offer_id))
    run_after_commit(db, lambda: alert_other_times.delay(*args))


def alert_other_times(agency_id: uuid.UUID, offer_id: uuid.UUID) -> None:
    """Email the recruiter that a candidate can't make any of the offered times."""
    with tenant_session(agency_id) as db:
        offer = db.get(InterviewOffer, offer_id)
        if offer is None or offer.created_by_user_id is None:
            return
        candidate = db.get(Candidate, offer.candidate_id)
        recruiter = db.get(User, offer.created_by_user_id)
        job = db.get(JobOrder, offer.job_id)
        assert candidate is not None and recruiter is not None
        title = (job.title if job else None) or "the role"
        lines = [f"{candidate.full_name} can't make any of the times offered for {title}."]
        if offer.other_times_note:
            lines += ["", f"They wrote: {offer.other_times_note}"]
        lines += [
            "",
            "Get new times from the client and offer them in StaffPilot, under Interviews.",
        ]
        meta: dict[str, object] = {
            "submission_id": offer.submission_id,
            "candidate_id": candidate.id,
        }
        try:
            connections.mailer_for(db, recruiter.id).send_plain(
                to=recruiter.email,
                subject=f"{candidate.full_name} needs other interview times"[:200],
                text="\n".join(lines),
            )
            action = "interview_offer.alert_sent"
        except (IntegrationError, EmailDeliveryError, EmailRejectedError) as exc:
            action = "interview_offer.alert_failed"
            meta["error"] = (getattr(exc, "message", None) or str(exc))[:300]
        log_activity(
            db,
            actor=Actor.system(),
            action=action,
            entity_type="interview_offer",
            entity_id=offer.id,
            metadata=meta,
        )
        db.commit()


def _log(db: Session, interview: Interview, action: str, **meta: object) -> None:
    log_activity(
        db,
        actor=Actor.system(),
        action=f"interview.{action}",
        entity_type="interview",
        entity_id=interview.id,
        metadata={"candidate_id": interview.candidate_id, **meta},
    )


def spec_for(db: Session, interview: Interview) -> EventSpec:
    """The event as the recruiter's calendar and the client contact see it. Never the
    candidate's phone or email: the agency owns that relationship."""
    candidate = db.get(Candidate, interview.candidate_id)
    job = db.get(JobOrder, interview.job_id)
    recruiter = db.get(User, interview.recruiter_user_id)
    assert candidate is not None and recruiter is not None
    title = f"Interview: {candidate.full_name} - {(job.title if job else None) or 'open role'}"
    kind = formatting.TYPE_LABELS[interview.interview_type].capitalize()
    lines = [f"{kind} with {candidate.full_name}."]
    if interview.client_contact_name:
        lines.append(f"Client contact: {interview.client_contact_name}")
    if interview.notes:
        lines += ["", interview.notes]
    attendees = (
        (Attendee(interview.client_contact_email, interview.client_contact_name),)
        if interview.client_contact_email
        else ()
    )
    return EventSpec(
        uid=interview.uid,
        sequence=interview.sequence,
        title=title,
        description="\n".join(lines),
        starts_at=interview.starts_at,
        ends_at=interview.ends_at,
        timezone=interview.timezone,
        organizer=Attendee(recruiter.email, recruiter.name),
        attendees=attendees,
        location=interview.location,
        meeting_link=interview.meeting_link,
    )


def _needs_sync(interview: Interview) -> bool:
    synced = interview.calendar_synced_sequence
    return synced is None or synced < interview.sequence


def _call(provider: CalendarProvider, interview: Interview, spec: EventSpec) -> ProviderEvent:
    if interview.status is InterviewStatus.CANCELLED:
        return provider.cancel_event(interview.calendar_event_id or spec.uid, spec)
    if interview.calendar_event_id is None:
        return provider.create_event(spec)
    return provider.update_event(interview.calendar_event_id, spec)


def _record_parties(
    db: Session, interview: Interview, result: ProviderEvent, provider: str
) -> None:
    """One notice per party for this version: what the provider did about their invitation."""
    cancelled = interview.status is InterviewStatus.CANCELLED
    kind = (
        NoticeKind.CANCEL
        if cancelled
        else NoticeKind.INVITE
        if interview.sequence == 0
        else NoticeKind.UPDATE
    )
    recruiter = db.get(User, interview.recruiter_user_id)
    parties = (
        (Party.RECRUITER, recruiter.email if recruiter else None),
        (Party.CLIENT, interview.client_contact_email),
    )
    failed = dict(result.failed)
    for audience, address in parties:
        if address and address in failed:
            status, detail = NoticeStatus.FAILED, failed[address]
        elif address and address in result.notified:
            status, detail = NoticeStatus.SENT, provider
        elif address and audience is Party.RECRUITER:
            status, detail = NoticeStatus.SENT, f"on your {provider} calendar"
        else:
            status, detail = None, None
        notices.queue_party(db, interview, kind, audience, address, status=status, detail=detail)


def _sync(db: Session, interview: Interview, now: datetime) -> None:
    if not _needs_sync(interview):
        return
    cancelled = interview.status is InterviewStatus.CANCELLED
    if interview.status not in (InterviewStatus.SCHEDULED, InterviewStatus.CANCELLED) or (
        cancelled and interview.calendar_event_id is None
    ):
        # Finished before it was ever on a calendar, or cancelled before it was: nothing owed.
        interview.calendar_synced_sequence = interview.sequence
        _log(db, interview, "calendar_skipped", status=interview.status)
        return
    spec = spec_for(db, interview)
    resolved = connections.resolve(db, interview.recruiter_user_id, interview.calendar_provider)
    note: str | None = None
    result: ProviderEvent | None = None
    error: CalendarError | None = None
    try:
        result = _call(resolved.provider, interview, spec)
        connections.record_use(db, resolved)
    except CalendarError as exc:
        connections.record_use(db, resolved, exc)
        error = exc
    if error is not None and resolved.name != connections.ICS_PROVIDER:
        # The calendar failed: email the invite instead, and say so on the interview.
        logger.warning("interview %s: %s failed (%s)", interview.id, resolved.name, error.message)
        note = f"{error.message} The invite was emailed instead."
        resolved = connections.resolve(db, interview.recruiter_user_id, connections.ICS_PROVIDER)
        try:
            result, error = _call(resolved.provider, interview, spec), None
        except CalendarError as exc:
            error = exc
    if result is None:
        assert error is not None
        interview.calendar_error = error.message[:500]
        _log(db, interview, "calendar_failed", error=error.message, provider=resolved.name)
        if interview.starts_at <= now:
            interview.calendar_synced_sequence = interview.sequence  # too late to matter
        return
    interview.calendar_error = note[:500] if note else None
    interview.calendar_provider = resolved.name
    interview.calendar_event_id = result.external_id
    interview.calendar_synced_sequence = interview.sequence
    _record_parties(db, interview, result, resolved.name)
    _log(
        db,
        interview,
        "calendar_synced",
        provider=resolved.name,
        sequence=interview.sequence,
        cancelled=cancelled,
        notified=list(result.notified),
    )


def send_queued(db: Session, interview: Interview, now: datetime) -> None:
    """Email the queued notices to the recruiter and the client contact."""
    rows = list(
        db.scalars(
            select(InterviewNotice).where(
                InterviewNotice.interview_id == interview.id,
                InterviewNotice.status == NoticeStatus.QUEUED,
            )
        )
    )
    if not rows:
        return
    mailer = connections.mailer_for(db, interview.recruiter_user_id)
    facts = notices.facts_for(db, interview, page=None)
    for row in rows:
        subject, body = notices.party_email(row.kind, facts)
        try:
            assert row.address is not None
            mailer.send_plain(to=row.address, subject=subject[:200], text=body)
        except (IntegrationError, EmailDeliveryError, EmailRejectedError) as exc:
            row.status = NoticeStatus.FAILED
            row.detail = (getattr(exc, "message", None) or str(exc))[:500]
            _log(
                db,
                interview,
                "notice_failed",
                kind=row.kind,
                audience=row.audience,
                error=row.detail,
            )
        else:
            row.status, row.sent_at = NoticeStatus.SENT, now
            _log(db, interview, "notice_sent", kind=row.kind, audience=row.audience)


def process(agency_id: uuid.UUID, interview_id: uuid.UUID, now: datetime | None = None) -> None:
    now = now or clock.now()
    with tenant_session(agency_id) as db:
        interview = db.scalar(
            select(Interview)
            .where(Interview.id == interview_id)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        if interview is None:
            return
        _sync(db, interview, now)
        reminders.queue_due(db, interview, now)
        send_queued(db, interview, now)
        db.commit()


def dispatch(now: datetime | None = None) -> int:
    """Process every interview that has work owed (the beat task, once a minute). Returns how
    many it looked at."""
    now = now or clock.now()
    rows = cross_tenant_lookup_all("lookup_interview_due", now, DISPATCH_LIMIT)
    for row in rows:
        try:
            process(row.agency_id, row.interview_id, now)
        except Exception:
            logger.exception("interview %s: processing failed", row.interview_id)
    return len(rows)
