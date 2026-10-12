"""The candidate's side: the public page at /i/<token>. No HTTP here.

- The token (128 random bits) is the only key: lookup_interview_link finds the agency, then
  everything runs in that agency's tenant session.
- Picking a time takes the offer's row lock first, then the slot's, and a partial unique index
  backs that up across offers, so two candidates can never hold the same time.
- A booked candidate can move to another open time or cancel until the agency's cutoff (24 hours
  before the start by default); after that it is their recruiter's call.
- The page never shows the client's name, rates or the recruiter's notes. Every write is logged
  (system actor: the candidate isn't a user).
"""

import re
import uuid
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.outreach.rendering import first_name
from app.modules.scheduling import agency_settings, calendar_sync, clock, ics, lifecycle, notices
from app.modules.scheduling.models import (
    Interview,
    InterviewOffer,
    InterviewStatus,
    OfferStatus,
    Party,
)
from app.modules.scheduling.offers import effective_status, lock_submission
from app.modules.scheduling.providers.base import Attendee, EventSpec
from app.modules.scheduling.schemas import PublicBookingOut, PublicOut, PublicSlotOut
from app.modules.submissions.models import Submission

_TOKEN = re.compile(r"[0-9a-f]{32}")
# Asking for other times emails the recruiter; no more than once an hour per link.
OTHER_TIMES_GAP = timedelta(hours=1)


def _ids(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    found = cross_tenant_lookup("lookup_interview_link", token) if _TOKEN.fullmatch(token) else None
    if found is None:
        raise NotFoundError("This link isn't valid.")
    return found.agency_id, found.offer_id


def _lock_offer(db: Session, offer_id: uuid.UUID) -> InterviewOffer:
    offer = db.scalar(
        select(InterviewOffer)
        .where(InterviewOffer.id == offer_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if offer is None:
        raise NotFoundError("This link isn't valid.")
    return offer


def _log(db: Session, offer: InterviewOffer, action: str, **meta: object) -> None:
    log_activity(
        db,
        actor=Actor.system(),
        action=f"interview_offer.{action}",
        entity_type="interview_offer",
        entity_id=offer.id,
        metadata={
            "submission_id": offer.submission_id,
            "job_id": offer.job_id,
            "candidate_id": offer.candidate_id,
            **meta,
        },
    )


def current_interview(db: Session, offer: InterviewOffer) -> Interview | None:
    """The interview this offer produced that still stands (upcoming, or already held)."""
    return db.scalar(
        select(Interview)
        .where(Interview.offer_id == offer.id, Interview.status != InterviewStatus.CANCELLED)
        .order_by(Interview.created_at.desc())
        .limit(1)
    )


def _can_change(interview: Interview, cutoff_hours: int, now: datetime) -> bool:
    return (
        interview.status is InterviewStatus.SCHEDULED
        and interview.starts_at - timedelta(hours=cutoff_hours) > now
    )


def _status(
    db: Session, offer: InterviewOffer, now: datetime
) -> Literal["open", "booked", "expired", "cancelled"]:
    status = effective_status(offer, now)
    if status is OfferStatus.OPEN:
        submission = db.get(Submission, offer.submission_id)
        if submission is None or submission.status not in lifecycle.LIVE:
            return "cancelled"  # the submission was withdrawn or closed
    return status.value  # type: ignore[return-value]


def _public(db: Session, offer: InterviewOffer, now: datetime) -> PublicOut:
    agency, job = db.get(Agency, offer.agency_id), db.get(JobOrder, offer.job_id)
    candidate = db.get(Candidate, offer.candidate_id)
    assert agency is not None and candidate is not None
    cutoff = agency_settings.load(agency).candidate_cutoff_hours
    status = _status(db, offer, now)
    interview = current_interview(db, offer) if status == "booked" else None
    booking = None
    open_slots = []
    if interview is not None:
        can_change = _can_change(interview, cutoff, now)
        booking = PublicBookingOut(
            starts_at=interview.starts_at,
            ends_at=interview.ends_at,
            interview_type=interview.interview_type,
            location=interview.location,
            meeting_link=interview.meeting_link,
            can_change_until=interview.starts_at - timedelta(hours=cutoff),
            can_change=can_change,
        )
        if can_change:
            open_slots = lifecycle.available_slots(db, offer, now)
    elif status == "open":
        open_slots = lifecycle.available_slots(db, offer, now)
    return PublicOut(
        agency_name=agency.name,
        candidate_first_name=first_name(candidate.full_name),
        job_title=(job.title if job else None) or "this role",
        status=status,
        interview_type=offer.interview_type,
        duration_minutes=offer.duration_minutes,
        timezone=offer.timezone,
        expires_at=offer.expires_at,
        slots=[
            PublicSlotOut(id=s.id, starts_at=s.starts_at, ends_at=s.ends_at) for s in open_slots
        ],
        booking=booking,
        other_times_requested=offer.other_times_requested_at is not None,
        cutoff_hours=cutoff,
    )


def view(token: str) -> PublicOut:
    agency_id, offer_id = _ids(token)
    with tenant_session(agency_id) as db:
        offer = db.get(InterviewOffer, offer_id)
        if offer is None:
            raise NotFoundError("This link isn't valid.")
        return _public(db, offer, clock.now())


def book(token: str, slot_id: uuid.UUID) -> PublicOut:
    agency_id, offer_id = _ids(token)
    now = clock.now()
    with tenant_session(agency_id) as db:
        offer = _lock_offer(db, offer_id)
        if offer.status is OfferStatus.BOOKED:
            raise ConflictError("You've already picked a time. Reload the page to see it.")
        state = _status(db, offer, now)
        if state == "expired":
            raise ConflictError("This link has expired. Ask your recruiter for new times.")
        if state != "open":
            raise ConflictError("This link is no longer active. Contact your recruiter.")
        submission = lock_submission(db, offer.submission_id)
        slot = lifecycle.take_slot(db, offer, slot_id, now)
        lifecycle.create_interview(
            db, offer, slot, submission, booked_by=Party.CANDIDATE, actor=Actor.system(), now=now
        )
        _log(db, offer, "booked", slot_id=slot.id)
        db.commit()
        return _public(db, offer, now)


def _booked(db: Session, offer: InterviewOffer, now: datetime) -> tuple[Interview, int]:
    """The interview the candidate may change, and the cutoff in hours; or a conflict."""
    agency = db.get(Agency, offer.agency_id)
    assert agency is not None
    cutoff = agency_settings.load(agency).candidate_cutoff_hours
    interview = current_interview(db, offer)
    if offer.status is not OfferStatus.BOOKED or interview is None:
        raise ConflictError("There's no interview to change.")
    interview = lifecycle.lock_interview(db, interview.id)
    if not _can_change(interview, cutoff, now):
        raise ConflictError(
            f"Changes close {cutoff} hours before the interview. Please contact your recruiter."
            if interview.status is InterviewStatus.SCHEDULED
            else "This interview is no longer scheduled."
        )
    return interview, cutoff


def reschedule(token: str, slot_id: uuid.UUID) -> PublicOut:
    agency_id, offer_id = _ids(token)
    now = clock.now()
    with tenant_session(agency_id) as db:
        offer = _lock_offer(db, offer_id)
        interview, _ = _booked(db, offer, now)
        if slot_id == interview.slot_id:
            raise ConflictError("That's the time you already have. Pick another.")
        slot = lifecycle.take_slot(db, offer, slot_id, now)
        lifecycle.reschedule(
            db,
            interview,
            starts_at=slot.starts_at,
            ends_at=slot.ends_at,
            new_slot=slot,
            by=Party.CANDIDATE,
            actor=Actor.system(),
            now=now,
        )
        _log(db, offer, "rescheduled", slot_id=slot.id)
        db.commit()
        return _public(db, offer, now)


def cancel(token: str, reason: str | None) -> PublicOut:
    agency_id, offer_id = _ids(token)
    now = clock.now()
    with tenant_session(agency_id) as db:
        offer = _lock_offer(db, offer_id)
        interview, _ = _booked(db, offer, now)
        lifecycle.cancel(
            db,
            interview,
            by=Party.CANDIDATE,
            reason=reason,
            reoffer=True,
            actor=Actor.system(),
            now=now,
        )
        _log(db, offer, "candidate_cancelled", reason=reason)
        db.commit()
        return _public(db, offer, now)


def other_times(token: str, note: str | None) -> PublicOut:
    """The candidate can't make any time: flag it for the recruiter (an email, at most hourly)."""
    agency_id, offer_id = _ids(token)
    now = clock.now()
    with tenant_session(agency_id) as db:
        offer = _lock_offer(db, offer_id)
        if offer.status not in (OfferStatus.OPEN, OfferStatus.BOOKED, OfferStatus.EXPIRED):
            raise ConflictError("This link is no longer active. Contact your recruiter.")
        first = offer.other_times_requested_at
        alert = first is None or first <= now - OTHER_TIMES_GAP
        offer.other_times_requested_at, offer.other_times_note = now, note
        _log(db, offer, "other_times_requested", note=note)
        if alert:
            calendar_sync.enqueue_other_times(db, offer.agency_id, offer.id)
        db.commit()
        return _public(db, offer, now)


def calendar_file(token: str) -> tuple[str, bytes]:
    """The booked time as a downloadable .ics (METHOD:PUBLISH, no attendees): "Add to
    calendar" for the candidate. Same UID as the recruiter's invite, so a later change updates
    the event they already added."""
    agency_id, offer_id = _ids(token)
    now = clock.now()
    with tenant_session(agency_id) as db:
        offer = db.get(InterviewOffer, offer_id)
        interview = current_interview(db, offer) if offer is not None else None
        if offer is None or interview is None or interview.status is not InterviewStatus.SCHEDULED:
            raise NotFoundError("There's no upcoming interview on this link.")
        facts = notices.facts_for(db, interview, page=notices.page_url(offer.token))
        description = [f"Interview arranged by {facts.agency}."]
        if interview.notes:
            description += ["", interview.notes]
        spec = EventSpec(
            uid=interview.uid,
            sequence=interview.sequence,
            title=f"Interview: {facts.job_title}",
            description="\n".join(description),
            starts_at=interview.starts_at,
            ends_at=interview.ends_at,
            timezone=interview.timezone,
            organizer=Attendee(""),
            location=interview.location,
            meeting_link=interview.meeting_link,
        )
        return "interview.ics", ics.build(spec, "PUBLISH", now=now).encode()
