"""Queueing outreach: "contact top N", one candidate from the Contact sheet, and replies from
the Inbox. No HTTP here, and nothing is sent here: delivery.py sends each queued message in a
Celery task, after checking consent again.
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency, User
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder, JobStatus
from app.modules.matching.models import Match
from app.modules.outreach import agency_settings, compliance, rendering
from app.modules.outreach.agency_settings import OutreachSettings
from app.modules.outreach.models import (
    BlockReason,
    Channel,
    Direction,
    MessageKind,
    MessageStatus,
    MessageTemplate,
    OutreachMessage,
    OutreachThread,
)

ATTRIBUTION_WINDOW = timedelta(days=30)
BLOCK_TEXT = {
    BlockReason.OPTED_OUT: "This contact opted out on this channel.",
    BlockReason.NO_CONSENT: "This candidate hasn't agreed to text messages.",
    BlockReason.NO_ADDRESS: "There's no phone number or email address on file for this channel.",
    BlockReason.INVALID_ADDRESS: "Texts can only go to US phone numbers.",
    BlockReason.DO_NOT_USE: "This candidate is marked do not use.",
    BlockReason.LIMIT_REACHED: "This candidate already got the most messages allowed for now.",
    BlockReason.NO_SMS_NUMBER: "Add your agency's texting number in Settings → Outreach first.",
    BlockReason.NO_POSTAL_ADDRESS: (
        "Add your agency's postal address in Settings → Outreach first; every email includes it."
    ),
    BlockReason.ALREADY_CONTACTED: "Already contacted about this job.",
}
_VARIABLE_TEXT = {
    "rate": "the job has no pay rate",
    "location": "the job has no location",
    "job_title": "the job has no title",
}


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class Sender:
    agency: Agency
    settings: OutreachSettings
    user_id: uuid.UUID | None
    user_name: str | None


def sender(db: Session, agency_id: uuid.UUID, user_id: uuid.UUID | None) -> Sender:
    agency = db.get(Agency, agency_id)
    if agency is None:
        raise NotFoundError("Agency not found.")
    user = db.get(User, user_id) if user_id else None
    return Sender(agency, agency_settings.load(agency), user_id, user.name if user else None)


@dataclass(frozen=True, slots=True)
class TemplateText:
    subject: str | None
    body: str
    id: uuid.UUID | None = None


def built_in(channel: Channel) -> TemplateText:
    if channel is Channel.SMS:
        return TemplateText(None, rendering.DEFAULT_SMS)
    return TemplateText(rendering.DEFAULT_EMAIL_SUBJECT, rendering.DEFAULT_EMAIL)


def template_for(db: Session, channel: Channel, template_id: uuid.UUID | None) -> TemplateText:
    stmt = select(MessageTemplate).where(
        MessageTemplate.channel == channel, MessageTemplate.archived_at.is_(None)
    )
    if template_id is not None:
        row = db.scalar(stmt.where(MessageTemplate.id == template_id))
        if row is None:
            raise DomainError(f"Choose a {channel.value} template.")
    else:
        row = db.scalar(stmt.where(MessageTemplate.is_default).limit(1))
        if row is None:
            return built_in(channel)
    return TemplateText(row.subject, row.body, row.id)


def values(ctx: Sender, job: JobOrder | None, candidate: Candidate | None) -> dict[str, str | None]:
    result: dict[str, str | None] = {
        "first_name": rendering.first_name(candidate.full_name if candidate else None),
        "recruiter_name": ctx.user_name or ctx.agency.name,
        "agency_name": ctx.agency.name,
    }
    if job is not None:
        unit = job.rate_unit.value if job.rate_unit else None
        remote = job.remote_type.value if job.remote_type else None
        result |= {
            "job_title": job.title,
            "rate": rendering.rate_text(job.pay_rate_min, job.pay_rate_max, unit),
            "location": rendering.location_text(job.city, job.state, remote),
        }
    return result


def render(template: TemplateText, vals: dict[str, str | None]) -> rendering.Rendered:
    try:
        subject = rendering.render(template.subject, vals) if template.subject else None
        body = rendering.render(template.body, vals)
    except rendering.MissingValueError as exc:
        why = _VARIABLE_TEXT.get(exc.variable, "there's no value for it")
        raise DomainError(f"The template uses {{{{{exc.variable}}}}}, but {why}.") from None
    return rendering.Rendered(
        subject.replace(rendering.PERSONAL_NOTE, "").strip() if subject else None, body
    )


def address_of(candidate: Candidate, channel: Channel) -> str | None:
    return candidate.phone if channel is Channel.SMS else candidate.email


def thread_for(
    db: Session, channel: Channel, address: str, candidate_id: uuid.UUID | None
) -> OutreachThread:
    thread = db.scalar(
        select(OutreachThread)
        .where(OutreachThread.channel == channel, OutreachThread.address == address)
        .with_for_update()
    )
    if thread is None:
        thread = OutreachThread(id=uuid.uuid4(), channel=channel, address=address)
        db.add(thread)
    if thread.candidate_id is None and candidate_id is not None:
        thread.candidate_id = candidate_id
    return thread


def enqueue_send(db: Session, agency_id: uuid.UUID, message_id: uuid.UUID) -> None:
    from app.modules.outreach.tasks import send_message

    args = (str(agency_id), str(message_id))
    run_after_commit(db, lambda: send_message.delay(*args))


def queue(
    db: Session,
    ctx: Sender,
    *,
    channel: Channel,
    address: str,
    candidate: Candidate | None,
    job_id: uuid.UUID | None,
    rendered: rendering.Rendered,
    verdict: compliance.Verdict,
    kind: MessageKind,
    personalize: bool,
    template_id: uuid.UUID | None = None,
    batch_id: uuid.UUID | None = None,
    thread: OutreachThread | None = None,
    actor: Actor | None = None,
) -> OutreachMessage:
    thread = thread or thread_for(db, channel, address, candidate.id if candidate else None)
    scheduled = verdict.send_after is not None
    message = OutreachMessage(
        id=uuid.uuid4(),
        thread=thread,
        candidate_id=candidate.id if candidate else None,
        job_id=job_id,
        batch_id=batch_id,
        template_id=template_id,
        channel=channel,
        direction=Direction.OUTBOUND,
        kind=kind,
        status=MessageStatus.SCHEDULED if scheduled else MessageStatus.QUEUED,
        subject=rendered.subject,
        body=rendered.body,
        personalize=personalize and rendering.PERSONAL_NOTE in rendered.body,
        to_address=address,
        reply_token=secrets.token_hex(16) if channel is Channel.EMAIL else None,
        send_after=verdict.send_after,
        sent_by_user_id=ctx.user_id,
    )
    db.add(message)
    thread.owner_user_id = ctx.user_id or thread.owner_user_id
    actor = actor or (Actor.user(ctx.user_id) if ctx.user_id else Actor.system())
    log_activity(
        db,
        actor=actor,
        action="outreach_message.queued",
        entity_type="outreach_message",
        entity_id=message.id,
        metadata={
            "channel": channel,
            "job_id": job_id,
            "candidate_id": message.candidate_id,
            "batch_id": batch_id,
            "scheduled_for": verdict.send_after,
        },
    )
    if not scheduled:
        enqueue_send(db, ctx.agency.id, message.id)
    return message


def open_job(db: Session, job_id: uuid.UUID) -> JobOrder:
    job = db.get(JobOrder, job_id)
    if job is None:
        raise NotFoundError("Job not found.")
    if job.status not in (JobStatus.ACTIVE, JobStatus.ON_HOLD):
        raise ConflictError("Activate the job before contacting candidates.")
    return job


def _match(db: Session, match_id: uuid.UUID) -> Match:
    match = db.scalar(
        select(Match).where(Match.id == match_id).options(selectinload(Match.candidate))
    )
    if match is None:
        raise NotFoundError("Match not found.")
    return match


def _checked(
    db: Session, ctx: Sender, channel: Channel, candidate: Candidate, kind: MessageKind
) -> tuple[str, compliance.Verdict]:
    address = address_of(candidate, channel)
    verdict = compliance.check(
        db,
        agency=ctx.agency,
        settings=ctx.settings,
        channel=channel,
        address=address,
        candidate=candidate,
        kind=kind,
    )
    if verdict.block is not None:
        raise DomainError(BLOCK_TEXT[verdict.block])
    assert address is not None
    return address, verdict


@dataclass(frozen=True, slots=True)
class Draft:
    subject: str | None
    body: str
    personalized: bool


def draft_for_match(
    tenant: TenantContext,
    match_id: uuid.UUID,
    *,
    channel: Channel,
    template_id: uuid.UUID | None,
    personalize: bool,
) -> Draft:
    """The message a recruiter can edit before sending: the template, with the AI's note."""
    from app.modules.outreach import personalize as ai

    db = tenant.db
    match = _match(db, match_id)
    job = open_job(db, match.job_id)
    ctx = sender(db, tenant.agency_id, tenant.user_id)
    rendered = render(template_for(db, channel, template_id), values(ctx, job, match.candidate))
    note = None
    if personalize and rendering.PERSONAL_NOTE in rendered.body:
        data = ai.note_input(db, job, match.candidate_id)
        db.rollback()  # end the read transaction before the AI call
        written = ai.write_note(data, channel) if data else None
        note = written.text if written else None
    body = rendering.fill_note(rendered.body, note)
    return Draft(rendered.subject, body, note is not None)


def send_to_match(
    tenant: TenantContext,
    match_id: uuid.UUID,
    *,
    channel: Channel,
    template_id: uuid.UUID | None,
    subject: str | None,
    body: str | None,
    personalize: bool,
) -> OutreachMessage:
    """One message from the Contact sheet: an edited draft (`body`) or the template."""
    db = tenant.db
    match = _match(db, match_id)
    job = open_job(db, match.job_id)
    ctx = sender(db, tenant.agency_id, tenant.user_id)
    candidate = match.candidate
    address, verdict = _checked(db, ctx, channel, candidate, MessageKind.OUTREACH)
    if body is not None:
        if channel is Channel.EMAIL and not (subject or "").strip():
            raise DomainError("Add a subject.")
        rendered = rendering.Rendered(subject.strip() if subject else None, body.strip())
        text_id, personalize = None, False
    else:
        text = template_for(db, channel, template_id)
        rendered, text_id = render(text, values(ctx, job, candidate)), text.id
    if not rendered.body:
        raise DomainError("Write the message.")
    message = queue(
        db,
        ctx,
        channel=channel,
        address=address,
        candidate=candidate,
        job_id=job.id,
        rendered=rendered,
        verdict=verdict,
        kind=MessageKind.OUTREACH,
        personalize=personalize,
        template_id=text_id,
    )
    db.commit()
    return message


def last_job(db: Session, thread_id: uuid.UUID, now: datetime) -> uuid.UUID | None:
    """The job of the latest message we sent in the thread (inbound replies belong to it)."""
    latest = db.execute(
        select(OutreachMessage.id, OutreachMessage.job_id)
        .where(
            OutreachMessage.thread_id == thread_id,
            OutreachMessage.direction == Direction.OUTBOUND,
            OutreachMessage.created_at > now - ATTRIBUTION_WINDOW,
        )
        .order_by(OutreachMessage.created_at.desc())
        .limit(1)
    ).first()
    if latest is None:
        return None
    from app.modules.reactivation.models import Recipient

    if db.scalar(select(Recipient.id).where(Recipient.message_id == latest.id)) is not None:
        return None
    return latest.job_id


def reply(
    tenant: TenantContext, thread_id: uuid.UUID, *, subject: str | None, body: str
) -> OutreachMessage:
    """A recruiter's message in an Inbox conversation."""
    db = tenant.db
    thread = db.scalar(
        select(OutreachThread).where(OutreachThread.id == thread_id).with_for_update()
    )
    if thread is None:
        raise NotFoundError("Conversation not found.")
    body = body.strip()
    if not body:
        raise DomainError("Write the message.")
    ctx = sender(db, tenant.agency_id, tenant.user_id)
    candidate = db.get(Candidate, thread.candidate_id) if thread.candidate_id else None
    now = _now()
    kind = (
        MessageKind.REPLY if compliance.recently_wrote(db, thread.id, now) else MessageKind.OUTREACH
    )
    verdict = compliance.check(
        db,
        agency=ctx.agency,
        settings=ctx.settings,
        channel=thread.channel,
        address=thread.address,
        candidate=candidate,
        kind=kind,
        now=now,
    )
    if verdict.block is not None:
        raise DomainError(BLOCK_TEXT[verdict.block])
    if thread.channel is Channel.EMAIL and not subject:
        subject = db.scalar(
            select(OutreachMessage.subject)
            .where(OutreachMessage.thread_id == thread.id, OutreachMessage.subject.is_not(None))
            .order_by(OutreachMessage.created_at.desc())
            .limit(1)
        )
        subject = (
            f"Re: {subject.removeprefix('Re: ')}" if subject else f"Message from {ctx.agency.name}"
        )
    message = queue(
        db,
        ctx,
        channel=thread.channel,
        address=thread.address,
        candidate=candidate,
        job_id=last_job(db, thread.id, now),
        rendered=rendering.Rendered(subject if thread.channel is Channel.EMAIL else None, body),
        verdict=verdict,
        kind=kind,
        personalize=False,
        thread=thread,
    )
    thread.needs_reply = False
    db.commit()
    return message
