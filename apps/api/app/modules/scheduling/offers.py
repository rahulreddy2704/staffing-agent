"""Collecting the client's interview times and sending the candidate the pick-a-time link.

A recruiter enters the times the client proposed for a submission that went out. The link goes
to the candidate through outreach's normal path, as pre-screen's does: consent, opt-outs, quiet
hours and limits apply, and a link the rules refuse is recorded with the reason, not sent around
them. One open offer per submission: a new one withdraws the old.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate, CandidateStatus
from app.modules.clients.models import Client
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.outreach import compliance, rendering, sending
from app.modules.outreach.models import BlockReason, Channel, MessageKind, OutreachThread
from app.modules.scheduling import agency_settings, clock, formatting, notices, slots
from app.modules.scheduling.models import (
    Interview,
    InterviewOffer,
    InterviewSlot,
    InterviewStatus,
    InterviewType,
    OfferStatus,
    SlotStatus,
)
from app.modules.scheduling.schemas import OfferIn
from app.modules.submissions.models import Submission, SubmissionStatus

# A submission can be scheduled once its profile reached the client.
OFFERABLE = (
    SubmissionStatus.APPLIED,
    SubmissionStatus.VENDOR_ACK,
    SubmissionStatus.INTERVIEW,
)
CHANNELS = {
    "auto": (Channel.SMS, Channel.EMAIL),
    "sms": (Channel.SMS,),
    "email": (Channel.EMAIL,),
}


def lock_submission(db: Session, submission_id: uuid.UUID) -> Submission:
    submission = db.scalar(
        select(Submission)
        .where(Submission.id == submission_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if submission is None:
        raise NotFoundError("Submission not found.")
    return submission


def effective_status(offer: InterviewOffer, now: datetime) -> OfferStatus:
    """An open offer past its expiry reads as expired, without a job to flip it."""
    if offer.status is OfferStatus.OPEN and offer.expires_at <= now:
        return OfferStatus.EXPIRED
    return offer.status


def get(db: Session, offer_id: uuid.UUID) -> InterviewOffer:
    offer = db.get(InterviewOffer, offer_id)
    if offer is None:
        raise NotFoundError("Interview offer not found.")
    return offer


def slots_of(db: Session, offer_id: uuid.UUID) -> list[InterviewSlot]:
    return list(
        db.scalars(
            select(InterviewSlot)
            .where(InterviewSlot.offer_id == offer_id)
            .order_by(InterviewSlot.starts_at)
        )
    )


def _log(db: Session, actor: Actor, offer: InterviewOffer, action: str, **meta: object) -> None:
    log_activity(
        db,
        actor=actor,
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


def release(db: Session, offer: InterviewOffer, *, status: OfferStatus) -> None:
    """Close an offer and take its unused times back."""
    offer.status = status
    for slot in slots_of(db, offer.id):
        if slot.status is SlotStatus.OPEN:
            slot.status = SlotStatus.WITHDRAWN


# --- the link -------------------------------------------------------------------------------


def link_url(token: str) -> str:
    return notices.page_url(token)


def _link_message(
    channel: Channel,
    offer: InterviewOffer,
    *,
    name: str,
    title: str,
    agency: str,
    signature: str,
    days: int,
) -> rendering.Rendered:
    url = link_url(offer.token)
    what = f"{offer.duration_minutes} min {formatting.TYPE_LABELS[offer.interview_type]}"
    if channel is Channel.SMS:
        return rendering.Rendered(
            None,
            f"Hi {name}, good news: the client wants to interview you for the {title} role "
            f"({what}). Pick a time that works: {url}",
        )
    body = (
        f"Hi {name},\n\nThe client would like to interview you for the {title} role ({what}). "
        f"Pick a time that works for you:\n\n{url}\n\nThe link works for {days} days. If none of "
        f"the times suit you, the page lets you ask for others.\n\n{signature}"
    )
    return rendering.Rendered(f"Pick a time to interview: {title}", body)


def _thread(db: Session, channel: Channel, address: str) -> OutreachThread | None:
    return db.scalar(
        select(OutreachThread).where(
            OutreachThread.channel == channel, OutreachThread.address == address
        )
    )


def queue_link(
    db: Session, offer: InterviewOffer, *, preference: str = "auto", now: datetime
) -> bool:
    """Queue the link through outreach on the first allowed channel. False (and the reason on
    the offer) when every channel is refused."""
    candidate = db.get(Candidate, offer.candidate_id)
    job = db.get(JobOrder, offer.job_id)
    assert candidate is not None and job is not None
    ctx = sending.sender(db, offer.agency_id, offer.created_by_user_id)
    days = agency_settings.load(ctx.agency).link_days
    blocks: list[BlockReason] = []
    for channel in CHANNELS[preference]:
        address = sending.address_of(candidate, channel)
        thread = _thread(db, channel, address) if address else None
        # The candidate usually just wrote, so a link in reply needs no limits or quiet hours.
        kind = (
            MessageKind.REPLY
            if compliance.recently_wrote(db, thread.id if thread else None, now)
            else MessageKind.OUTREACH
        )
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=channel,
            address=address,
            candidate=candidate,
            kind=kind,
            now=now,
        )
        if verdict.block is not None:
            blocks.append(verdict.block)
            if verdict.block in notices.HARD_REFUSALS:
                break  # an opt-out on one channel isn't an invitation to try the other
            continue
        assert address is not None
        message = sending.queue(
            db,
            ctx,
            channel=channel,
            address=address,
            candidate=candidate,
            job_id=offer.job_id,
            rendered=_link_message(
                channel,
                offer,
                name=rendering.first_name(candidate.full_name),
                title=job.title or "open",
                agency=ctx.agency.name,
                signature=ctx.user_name or ctx.agency.name,
                days=days,
            ),
            verdict=verdict,
            kind=kind,
            personalize=False,
        )
        db.flush()  # the message row first: no relationship tells the unit of work the order
        offer.link_message_id, offer.thread_id = message.id, message.thread_id
        offer.link_channel, offer.link_block_reason = channel, None
        _log(db, Actor.system(), offer, "link_queued", channel=channel, message_id=message.id)
        return True
    reason = min(blocks, key=notices.BLOCK_ORDER.index).value if blocks else "no_address"
    if offer.link_message_id is None:  # a link that already went out stays what it was
        offer.link_channel, offer.link_block_reason = None, reason
    _log(db, Actor.system(), offer, "link_blocked", reason=reason)
    return False


# --- making, resending and cancelling offers -------------------------------------------------


def _check_where(data: OfferIn) -> None:
    if data.interview_type is InterviewType.ONSITE and not data.location:
        raise DomainError("Add the address for an on-site interview.")
    if data.interview_type is InterviewType.VIDEO and not data.meeting_link:
        raise DomainError("Add the meeting link for a video interview.")


def _client_contact(db: Session, job: JobOrder, data: OfferIn) -> tuple[str | None, str | None]:
    if data.client_contact_email:
        return data.client_contact_name, str(data.client_contact_email)
    client = db.get(Client, job.client_id) if job.client_id else None
    for contact in (client.contacts if client else []) or []:
        email = (contact.get("email") or "").strip()
        if email:
            return data.client_contact_name or contact.get("name"), email.lower()
    return data.client_contact_name, None


def create(tenant: TenantContext, data: OfferIn) -> InterviewOffer:
    db = tenant.db
    now = clock.now()
    # Lock order: this submission's open offers, then the submission, then rows under them
    # (the candidate's page takes the offer first, so both sides agree).
    previous = list(
        db.scalars(
            select(InterviewOffer)
            .where(
                InterviewOffer.submission_id == data.submission_id,
                InterviewOffer.status == OfferStatus.OPEN,
            )
            .with_for_update()
        )
    )
    submission = lock_submission(db, data.submission_id)
    job = db.get(JobOrder, submission.job_id)
    candidate = db.get(Candidate, submission.candidate_id)
    assert job is not None and candidate is not None
    if job.kind is not JobKind.CLIENT_JOB_ORDER:
        raise DomainError("Interviews are scheduled for client job orders.")
    if submission.status not in OFFERABLE:
        if submission.status in (SubmissionStatus.READY, SubmissionStatus.PENDING_APPROVAL):
            raise DomainError("Send the submittal to the client before scheduling an interview.")
        raise DomainError("This submission is closed, so it can't be scheduled.")
    if candidate.status is CandidateStatus.DO_NOT_USE:
        raise DomainError("This candidate is marked do not use.")
    upcoming = db.scalar(
        select(Interview.id).where(
            Interview.submission_id == submission.id,
            Interview.status == InterviewStatus.SCHEDULED,
        )
    )
    if upcoming is not None:
        raise ConflictError("An interview is already booked. Reschedule it instead.")
    _check_where(data)

    from app.modules.auth.models import Agency

    agency = db.get(Agency, tenant.agency_id)
    assert agency is not None
    settings = agency_settings.load(agency)
    zone = data.timezone or settings.default_timezone
    times = slots.normalize(
        [item.starts_at for item in data.slots], zone, data.duration_minutes, now
    )
    contact_name, contact_email = _client_contact(db, job, data)

    for old in previous:
        release(db, old, status=OfferStatus.CANCELLED)
        _log(db, tenant.actor, old, "replaced")
    db.flush()  # the old offer leaves "open" before the new one arrives

    offer = InterviewOffer(
        id=uuid.uuid4(),
        submission_id=submission.id,
        job_id=job.id,
        candidate_id=candidate.id,
        created_by_user_id=tenant.user_id,
        expires_at=min(now + timedelta(days=settings.link_days), times[-1][0]),
        interview_type=data.interview_type,
        duration_minutes=data.duration_minutes,
        timezone=zone,
        meeting_link=data.meeting_link,
        location=data.location,
        notes=data.notes,
        client_contact_name=contact_name,
        client_contact_email=contact_email,
    )
    db.add(offer)
    for start, end in times:
        db.add(
            InterviewSlot(id=uuid.uuid4(), offer=offer, job_id=job.id, starts_at=start, ends_at=end)
        )
    db.flush()
    _log(
        db,
        tenant.actor,
        offer,
        "created",
        slots=len(times),
        interview_type=data.interview_type,
        timezone=zone,
    )
    queue_link(db, offer, preference=data.channel, now=now)
    db.commit()
    return offer


def resend(tenant: TenantContext, offer_id: uuid.UUID, preference: str = "auto") -> InterviewOffer:
    """Send the link again (or for the first time, when the rules had refused it)."""
    db = tenant.db
    offer = db.scalar(select(InterviewOffer).where(InterviewOffer.id == offer_id).with_for_update())
    if offer is None:
        raise NotFoundError("Interview offer not found.")
    now = clock.now()
    if effective_status(offer, now) is not OfferStatus.OPEN:
        raise ConflictError("This offer is closed. Offer times again to send a new link.")
    sent = queue_link(db, offer, preference=preference, now=now)
    db.commit()
    if not sent:
        raise DomainError(blocked_text(offer.link_block_reason))
    return offer


def cancel(tenant: TenantContext, offer_id: uuid.UUID) -> InterviewOffer:
    db = tenant.db
    offer = db.scalar(select(InterviewOffer).where(InterviewOffer.id == offer_id).with_for_update())
    if offer is None:
        raise NotFoundError("Interview offer not found.")
    if offer.status is OfferStatus.BOOKED:
        raise ConflictError("A time was booked. Cancel the interview instead.")
    if offer.status in (OfferStatus.CANCELLED, OfferStatus.EXPIRED):
        return offer
    release(db, offer, status=OfferStatus.CANCELLED)
    _log(db, tenant.actor, offer, "cancelled")
    db.commit()
    return offer


def blocked_text(reason: str | None) -> str:
    """Why the link wasn't sent, in words for the recruiter."""
    try:
        return sending.BLOCK_TEXT[BlockReason(reason)]
    except (KeyError, ValueError):
        return "The link couldn't be sent. Check the candidate's phone number and email."
