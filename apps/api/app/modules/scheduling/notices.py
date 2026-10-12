"""Messages about an interview, one row per party and version (InterviewNotice).

- The candidate's go through outreach as `service` messages, so consent, opt-outs and quiet hours
  apply (limits don't: the candidate asked for these by booking). A message the rules refuse is
  recorded as blocked, with the reason, and nothing else is tried around it.
- The recruiter's and the client contact's are emails. Invites and cancellations are the
  calendar provider's (calendar_sync.py); reminders and the recruiter's heads-ups are queued
  here and sent by calendar_sync.send_queued().
Every row is claimed before anything is sent, under the unique key, so no notice goes out twice.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency, User
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.outreach import compliance, rendering, sending
from app.modules.outreach.models import BlockReason, Channel, MessageKind
from app.modules.scheduling import formatting
from app.modules.scheduling.models import (
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewType,
    NoticeKind,
    NoticeStatus,
    Party,
)

REMINDERS = (NoticeKind.REMINDER_24H, NoticeKind.REMINDER_1H)
# When every channel refuses, the recruiter is told the most serious reason first.
BLOCK_ORDER = [
    BlockReason.DO_NOT_USE,
    BlockReason.OPTED_OUT,
    BlockReason.NO_CONSENT,
    BlockReason.LIMIT_REACHED,
    BlockReason.INVALID_ADDRESS,
    BlockReason.NO_ADDRESS,
    BlockReason.NO_SMS_NUMBER,
    BlockReason.NO_POSTAL_ADDRESS,
    BlockReason.ALREADY_CONTACTED,
]
HARD_REFUSALS = (BlockReason.DO_NOT_USE, BlockReason.OPTED_OUT)


def page_url(token: str) -> str:
    return f"{get_settings().web_app_url.rstrip('/')}/i/{token}"


@dataclass(frozen=True, slots=True)
class Facts:
    """What a message says about an interview."""

    candidate: str
    first_name: str
    agency: str
    job_title: str
    interview_type: InterviewType
    when: str
    when_range: str
    where: str | None
    page: str | None
    signature: str


def facts_for(db: Session, interview: Interview, *, page: str | None) -> Facts:
    candidate = db.get(Candidate, interview.candidate_id)
    job = db.get(JobOrder, interview.job_id)
    agency = db.get(Agency, interview.agency_id)
    recruiter = db.get(User, interview.recruiter_user_id)
    assert candidate is not None and agency is not None
    if interview.interview_type is InterviewType.ONSITE and interview.location:
        where = f"Location: {interview.location}"
    elif interview.interview_type is InterviewType.VIDEO and interview.meeting_link:
        where = f"Join: {interview.meeting_link}"
    else:
        where = None
    return Facts(
        candidate=candidate.full_name,
        first_name=rendering.first_name(candidate.full_name),
        agency=agency.name,
        job_title=(job.title if job else None) or "open",
        interview_type=interview.interview_type,
        when=formatting.when(interview.starts_at, interview.timezone),
        when_range=formatting.when_range(
            interview.starts_at, interview.ends_at, interview.timezone
        ),
        where=where,
        page=page,
        signature=recruiter.name if recruiter else agency.name,
    )


# --- the candidate's messages -----------------------------------------------------------------


def _sms(kind: NoticeKind, f: Facts) -> str:
    what = f"your {formatting.TYPE_LABELS[f.interview_type]} for the {f.job_title} role"
    where = f" {f.where}." if f.where else ""
    link = f" Details, add to calendar, change or cancel: {f.page}" if f.page else ""
    if kind is NoticeKind.INVITE:
        return f"Booked: {what}, {f.when}.{where}{link}"
    if kind is NoticeKind.UPDATE:
        return f"Updated: {what} is now {f.when}.{where}{link}"
    if kind is NoticeKind.CANCEL:
        return f"Cancelled: {what} on {f.when}. Reply to this message with any questions."
    if kind is NoticeKind.REMINDER_24H:
        return f"Reminder: {what} is {f.when}.{where}{link}"
    return f"Starting soon: {what} is at {f.when}.{where}{link}"


def candidate_message(kind: NoticeKind, channel: Channel, f: Facts) -> rendering.Rendered:
    if channel is Channel.SMS:
        return rendering.Rendered(None, _sms(kind, f))
    what = f"{formatting.TYPE_LABELS[f.interview_type]} for the {f.job_title} role"
    subjects = {
        NoticeKind.INVITE: f"Interview booked: {f.job_title}",
        NoticeKind.UPDATE: f"Interview time changed: {f.job_title}",
        NoticeKind.CANCEL: f"Interview cancelled: {f.job_title}",
        NoticeKind.REMINDER_24H: f"Reminder: your interview for {f.job_title}",
        NoticeKind.REMINDER_1H: f"Starting soon: your interview for {f.job_title}",
    }
    lead = {
        NoticeKind.INVITE: f"Your {what} is booked.",
        NoticeKind.UPDATE: f"Your {what} has a new time.",
        NoticeKind.CANCEL: f"Your {what} has been cancelled.",
        NoticeKind.REMINDER_24H: f"A reminder about your {what}.",
        NoticeKind.REMINDER_1H: f"Your {what} starts soon.",
    }[kind]
    lines = [f"Hi {f.first_name},", "", lead, "", f"When: {f.when_range}"]
    if f.where:
        lines.append(f.where)
    if f.page and kind is not NoticeKind.CANCEL:
        lines += ["", f"Add it to your calendar, change it or cancel: {f.page}"]
    lines += ["", f.signature]
    return rendering.Rendered(subjects[kind], "\n".join(lines))


def _existing(
    db: Session, interview: Interview, kind: NoticeKind, audience: Party
) -> InterviewNotice | None:
    return db.scalar(
        select(InterviewNotice).where(
            InterviewNotice.interview_id == interview.id,
            InterviewNotice.kind == kind,
            InterviewNotice.audience == audience,
            InterviewNotice.sequence == interview.sequence,
        )
    )


def _log(db: Session, interview: Interview, action: str, **meta: object) -> None:
    log_activity(
        db,
        actor=Actor.system(),
        action=f"interview.{action}",
        entity_type="interview",
        entity_id=interview.id,
        metadata={"candidate_id": interview.candidate_id, **meta},
    )


def candidate_notice(
    db: Session,
    interview: Interview,
    kind: NoticeKind,
    *,
    now: datetime,
    deadline: datetime | None = None,
) -> InterviewNotice | None:
    """Queue the candidate's message through outreach, once per kind and interview version.
    `deadline` is when it stops being useful (a reminder after the interview started): a text
    quiet hours would hold past it is skipped. None when this notice already exists."""
    if _existing(db, interview, kind, Party.CANDIDATE) is not None:
        return None
    candidate = db.get(Candidate, interview.candidate_id)
    offer = db.get(InterviewOffer, interview.offer_id) if interview.offer_id else None
    ctx = sending.sender(db, interview.agency_id, interview.recruiter_user_id)
    assert candidate is not None
    # The channel the link went out on first, then the other one.
    preferred = offer.link_channel if offer and offer.link_channel else Channel.SMS
    order = [preferred, Channel.EMAIL if preferred is Channel.SMS else Channel.SMS]
    page = page_url(offer.token) if offer else None
    facts = facts_for(db, interview, page=page)

    blocks: list[tuple[Channel, str | None, BlockReason]] = []
    too_late = False
    chosen = None
    for channel in order:
        address = sending.address_of(candidate, channel)
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=channel,
            address=address,
            candidate=candidate,
            kind=MessageKind.SERVICE,
            now=now,
        )
        if verdict.block is not None:
            blocks.append((channel, address, verdict.block))
            if verdict.block in HARD_REFUSALS:
                break  # an opt-out on one channel isn't an invitation to try the other
            continue
        if (
            deadline is not None
            and verdict.send_after is not None
            and verdict.send_after >= deadline
        ):
            too_late = True  # quiet hours would hold the text past the moment it is useful
            continue
        chosen = (channel, address, verdict)
        break

    notice = InterviewNotice(
        id=uuid.uuid4(),
        interview=interview,
        kind=kind,
        audience=Party.CANDIDATE,
        sequence=interview.sequence,
        channel=order[0],
        status=NoticeStatus.SENT,
    )
    if chosen is not None:
        notice.channel, notice.address = chosen[0], chosen[1]
        notice.sent_at = now
    elif too_late:
        notice.status, notice.detail = NoticeStatus.SKIPPED, "quiet_hours"
    else:
        worst = min(blocks, key=lambda block: BLOCK_ORDER.index(block[2]))
        notice.channel, notice.address = worst[0], worst[1]
        notice.status, notice.detail = NoticeStatus.BLOCKED, worst[2].value
    try:  # claim the notice before anything is queued
        with db.begin_nested():
            db.add(notice)
            db.flush()
    except IntegrityError:  # another worker queued it at the same moment
        return None
    if chosen is not None:
        channel, address, verdict = chosen
        assert address is not None
        message = sending.queue(
            db,
            ctx,
            channel=channel,
            address=address,
            candidate=candidate,
            job_id=interview.job_id,
            rendered=candidate_message(kind, channel, facts),
            verdict=verdict,
            kind=MessageKind.SERVICE,
            personalize=False,
        )
        db.flush()  # the message row first: no relationship tells the unit of work the order
        notice.outreach_message_id = message.id
    _log(
        db,
        interview,
        "notice_queued" if chosen is not None else "notice_not_sent",
        kind=kind,
        audience=Party.CANDIDATE,
        status=notice.status,
        reason=notice.detail,
    )
    return notice


# --- the recruiter's and the client's emails --------------------------------------------------


def queue_party(
    db: Session,
    interview: Interview,
    kind: NoticeKind,
    audience: Party,
    address: str | None,
    *,
    status: NoticeStatus | None = None,
    detail: str | None = None,
) -> InterviewNotice | None:
    """A notice to the recruiter or client contact. Left QUEUED for send_queued() to email,
    unless the caller already knows the outcome (the calendar provider sent the invite). No
    address: skipped."""
    if _existing(db, interview, kind, audience) is not None:
        return None
    if not address:
        status, detail = NoticeStatus.SKIPPED, detail or "no email address"
    notice = InterviewNotice(
        id=uuid.uuid4(),
        interview=interview,
        kind=kind,
        audience=audience,
        channel=Channel.EMAIL,
        address=address,
        sequence=interview.sequence,
        status=status or NoticeStatus.QUEUED,
        detail=detail,
    )
    try:
        with db.begin_nested():
            db.add(notice)
            db.flush()
    except IntegrityError:
        return None
    return notice


def party_email(kind: NoticeKind, f: Facts) -> tuple[str, str]:
    """(subject, body) of a reminder or heads-up email."""
    what = (
        f"{formatting.TYPE_LABELS[f.interview_type]} with {f.candidate} for the {f.job_title} role"
    )
    if kind in (NoticeKind.ALERT_BOOKED, NoticeKind.ALERT_RESCHEDULED, NoticeKind.ALERT_CANCELLED):
        verb = {
            NoticeKind.ALERT_BOOKED: "booked",
            NoticeKind.ALERT_RESCHEDULED: "moved",
            NoticeKind.ALERT_CANCELLED: "cancelled",
        }[kind]
        subject = f"{f.candidate} {verb} the {f.job_title} interview"
        body = [f"{f.candidate} {verb} the {what}.", "", f"When: {f.when_range}"]
        if kind is NoticeKind.ALERT_CANCELLED:
            body += [
                "",
                "The time went back on the link, so they or another candidate can pick it.",
            ]
        return subject, "\n".join(body)
    lead = "tomorrow" if kind is NoticeKind.REMINDER_24H else "in about an hour"
    subject = f"Interview {lead}: {f.candidate} - {f.job_title} ({f.when})"
    body = [f"Reminder: the {what} is {lead}.", "", f"When: {f.when_range}"]
    if f.where:
        body.append(f.where)
    return subject, "\n".join(body)
