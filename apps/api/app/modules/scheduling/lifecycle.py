"""An interview's life: booked, moved, cancelled, and how it went. Used by the candidate's page
(booking.py) and the recruiter's screens (service/router). No HTTP here.

Everything runs inside the caller's transaction, under these locks, always in this order: the
offer, the submission, the interview, then slots. The candidate's page and the recruiter's
screens take them the same way, so two people changing one interview wait for each other
instead of deadlocking. Every change that has to reach a calendar raises the interview's
`sequence` and queues calendar_sync.process() after the commit.
"""

import uuid
from datetime import datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency, User
from app.modules.scheduling import agency_settings, calendar_sync, notices, slots
from app.modules.scheduling.models import (
    Interview,
    InterviewOffer,
    InterviewSlot,
    InterviewStatus,
    NoticeKind,
    OfferStatus,
    Party,
    SlotStatus,
)
from app.modules.submissions import service as submissions
from app.modules.submissions.models import Submission, SubmissionStatus

OUTCOMES = {
    "completed": InterviewStatus.COMPLETED,
    "candidate_no_show": InterviewStatus.NO_SHOW_CANDIDATE,
    "client_no_show": InterviewStatus.NO_SHOW_CLIENT,
}
GONE = "That time was just taken. Pick another."
# Where a booked interview may be: sent, or already further along. Not closed.
LIVE = (SubmissionStatus.APPLIED, SubmissionStatus.VENDOR_ACK, SubmissionStatus.INTERVIEW)


def _log(db: Session, actor: Actor, interview: Interview, action: str, **meta: object) -> None:
    log_activity(
        db,
        actor=actor,
        action=f"interview.{action}",
        entity_type="interview",
        entity_id=interview.id,
        metadata={
            "submission_id": interview.submission_id,
            "job_id": interview.job_id,
            "candidate_id": interview.candidate_id,
            **meta,
        },
    )


def uid_for(interview_id: uuid.UUID) -> str:
    host = urlparse(get_settings().web_app_url).hostname or "staffpilot.local"
    return f"{interview_id.hex}@{host}"


def lock_interview(db: Session, interview_id: uuid.UUID) -> Interview:
    """Lock the interview under its offer (the lock order above)."""
    offer_id = db.scalar(select(Interview.offer_id).where(Interview.id == interview_id))
    if offer_id is not None:
        db.scalar(select(InterviewOffer.id).where(InterviewOffer.id == offer_id).with_for_update())
    interview = db.scalar(
        select(Interview)
        .where(Interview.id == interview_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if interview is None:
        raise NotFoundError("Interview not found.")
    return interview


def _slot(db: Session, slot_id: uuid.UUID | None) -> InterviewSlot | None:
    if slot_id is None:
        return None
    return db.scalar(
        select(InterviewSlot)
        .where(InterviewSlot.id == slot_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def taken_elsewhere(db: Session, offer: InterviewOffer) -> set[datetime]:
    """Times another offer for the same job already took (the client has one interviewer)."""
    return set(
        db.scalars(
            select(InterviewSlot.starts_at).where(
                InterviewSlot.job_id == offer.job_id,
                InterviewSlot.status == SlotStatus.TAKEN,
                InterviewSlot.offer_id != offer.id,
            )
        )
    )


def available_slots(db: Session, offer: InterviewOffer, now: datetime) -> list[InterviewSlot]:
    gone = taken_elsewhere(db, offer)
    return [
        slot
        for slot in db.scalars(
            select(InterviewSlot)
            .where(InterviewSlot.offer_id == offer.id, InterviewSlot.status == SlotStatus.OPEN)
            .order_by(InterviewSlot.starts_at)
        )
        if slot.starts_at >= now + slots.MIN_LEAD and slot.starts_at not in gone
    ]


def take_slot(
    db: Session, offer: InterviewOffer, slot_id: uuid.UUID, now: datetime
) -> InterviewSlot:
    """First come, first served. The slot row is locked, and the partial unique index on taken
    slots (one per job and start time) is the backstop when another candidate's offer carries
    the same time: whoever commits second gets a conflict."""
    slot = db.scalar(
        select(InterviewSlot)
        .where(InterviewSlot.id == slot_id, InterviewSlot.offer_id == offer.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if slot is None:
        raise NotFoundError("That time isn't on this link.")
    if (
        slot.status is not SlotStatus.OPEN
        or slot.starts_at < now + slots.MIN_LEAD
        or slot.starts_at in taken_elsewhere(db, offer)
    ):
        raise ConflictError(GONE)
    try:
        with db.begin_nested():
            slot.status = SlotStatus.TAKEN
            db.flush()
    except IntegrityError:
        raise ConflictError(GONE) from None
    return slot


def _release(slot: InterviewSlot | None, *, reoffer: bool) -> None:
    if slot is not None and slot.status is SlotStatus.TAKEN:
        slot.status = SlotStatus.OPEN if reoffer else SlotStatus.WITHDRAWN


def _recruiter_email(db: Session, interview: Interview) -> str | None:
    user = db.get(User, interview.recruiter_user_id)
    return user.email if user else None


def create_interview(
    db: Session,
    offer: InterviewOffer,
    slot: InterviewSlot,
    submission: Submission,
    *,
    booked_by: Party,
    actor: Actor,
    now: datetime,
) -> Interview:
    """The slot was taken: make the interview, move the submission to `interview` through
    BS6's set_status, tell everyone."""
    if submission.status not in LIVE:
        raise ConflictError("This interview is no longer available. Contact your recruiter.")
    assert offer.created_by_user_id is not None
    interview_id = uuid.uuid4()
    interview = Interview(
        id=interview_id,
        submission_id=submission.id,
        job_id=offer.job_id,
        candidate_id=offer.candidate_id,
        offer=offer,
        slot=slot,
        recruiter_user_id=offer.created_by_user_id,
        interview_type=offer.interview_type,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        timezone=offer.timezone,
        meeting_link=offer.meeting_link,
        location=offer.location,
        notes=offer.notes,
        client_contact_name=offer.client_contact_name,
        client_contact_email=offer.client_contact_email,
        uid=uid_for(interview_id),
        confirmed_at=now,
        booked_by=booked_by,
    )
    try:
        with db.begin_nested():
            db.add(interview)
            db.flush()
    except IntegrityError:  # one upcoming interview per submission
        raise ConflictError(
            "An interview is already booked. Ask your recruiter to change it."
        ) from None
    offer.status = OfferStatus.BOOKED
    submissions.set_status(
        db,
        submission,
        SubmissionStatus.INTERVIEW,
        actor=actor,
        note="Interview booked" if booked_by is Party.RECRUITER else "Candidate booked a time",
    )
    _log(db, actor, interview, "booked", starts_at=interview.starts_at, booked_by=booked_by)
    notices.candidate_notice(db, interview, NoticeKind.INVITE, now=now)
    if booked_by is Party.CANDIDATE:
        notices.queue_party(
            db, interview, NoticeKind.ALERT_BOOKED, Party.RECRUITER, _recruiter_email(db, interview)
        )
    calendar_sync.enqueue(db, interview.agency_id, interview.id)
    return interview


def _check_open(interview: Interview) -> None:
    if interview.status is not InterviewStatus.SCHEDULED:
        raise ConflictError("This interview is no longer scheduled.")


def reschedule(
    db: Session,
    interview: Interview,
    *,
    starts_at: datetime,
    ends_at: datetime,
    new_slot: InterviewSlot | None,
    by: Party,
    actor: Actor,
    now: datetime,
    zone: str | None = None,
    location: str | None = None,
    meeting_link: str | None = None,
) -> None:
    """Move a scheduled interview. A move to another of the offer's times (`new_slot`, already
    taken) frees the old one for the candidate or someone else; a time the recruiter set with
    the client has no slot."""
    _check_open(interview)
    if starts_at < now + slots.MIN_LEAD:
        raise DomainError("The new time must be at least an hour from now.")
    old_slot = _slot(db, interview.slot_id)
    _release(old_slot, reoffer=True)
    before = interview.starts_at
    interview.slot_id = new_slot.id if new_slot else None
    interview.starts_at, interview.ends_at = starts_at, ends_at
    if zone:
        interview.timezone = zone
    if location is not None:
        interview.location = location
    if meeting_link is not None:
        interview.meeting_link = meeting_link
    interview.sequence += 1
    interview.confirmed_at = now
    _log(
        db,
        actor,
        interview,
        "rescheduled",
        **{"from": before, "to": starts_at},
        by=by,
        sequence=interview.sequence,
    )
    notices.candidate_notice(db, interview, NoticeKind.UPDATE, now=now)
    if by is Party.CANDIDATE:
        notices.queue_party(
            db,
            interview,
            NoticeKind.ALERT_RESCHEDULED,
            Party.RECRUITER,
            _recruiter_email(db, interview),
        )
    calendar_sync.enqueue(db, interview.agency_id, interview.id)


def cancel(
    db: Session,
    interview: Interview,
    *,
    by: Party,
    reason: str | None,
    reoffer: bool,
    actor: Actor,
    now: datetime,
) -> None:
    """Cancel a scheduled interview. With `reoffer` its time goes back on the offer (which
    opens again for a fresh window) so the candidate or another can pick it; without, the
    client took it back."""
    _check_open(interview)
    interview.status = InterviewStatus.CANCELLED
    interview.cancelled_at, interview.cancelled_by = now, by
    interview.cancel_reason = reason
    interview.sequence += 1  # the calendar CANCEL has to outrank the last REQUEST
    _release(_slot(db, interview.slot_id), reoffer=reoffer)
    offer = db.get(InterviewOffer, interview.offer_id) if interview.offer_id else None
    if offer is not None and offer.status is OfferStatus.BOOKED:
        _reopen_or_close(db, offer, interview, reoffer=reoffer, now=now)
    _log(
        db,
        actor,
        interview,
        "cancelled",
        by=by,
        reason=reason,
        reoffered=reoffer,
        sequence=interview.sequence,
    )
    notices.candidate_notice(db, interview, NoticeKind.CANCEL, now=now)
    if by is Party.CANDIDATE:
        notices.queue_party(
            db,
            interview,
            NoticeKind.ALERT_CANCELLED,
            Party.RECRUITER,
            _recruiter_email(db, interview),
        )
    calendar_sync.enqueue(db, interview.agency_id, interview.id)


def _reopen_or_close(
    db: Session, offer: InterviewOffer, interview: Interview, *, reoffer: bool, now: datetime
) -> None:
    open_slots = available_slots(db, offer, now) if reoffer else []
    other_open = db.scalar(
        select(InterviewOffer.id).where(
            InterviewOffer.submission_id == offer.submission_id,
            InterviewOffer.status == OfferStatus.OPEN,
            InterviewOffer.id != offer.id,
        )
    )
    if open_slots and other_open is None:
        agency = db.get(Agency, offer.agency_id)
        assert agency is not None
        days = agency_settings.load(agency).link_days
        offer.status = OfferStatus.OPEN
        offer.expires_at = min(now + timedelta(days=days), open_slots[-1].starts_at)
        return
    # Nothing left to pick: the offer ends, and its unused times go back to the client.
    offer.status = OfferStatus.CANCELLED
    for slot in db.scalars(select(InterviewSlot).where(InterviewSlot.offer_id == offer.id)):
        if slot.status is SlotStatus.OPEN:
            slot.status = SlotStatus.WITHDRAWN


def set_outcome(
    db: Session, interview: Interview, outcome: str, *, user_id: uuid.UUID, now: datetime
) -> None:
    """The recruiter records how it went: completed, or a no-show by either side."""
    if interview.status is not InterviewStatus.SCHEDULED:
        raise ConflictError(f"This interview is already marked {interview.status.value}.")
    if now < interview.starts_at:
        raise DomainError("You can record how it went once the interview has started.")
    interview.status = OUTCOMES[outcome]
    interview.outcome_at, interview.outcome_by_user_id = now, user_id
    _log(db, Actor.user(user_id), interview, "outcome_recorded", outcome=interview.status)
