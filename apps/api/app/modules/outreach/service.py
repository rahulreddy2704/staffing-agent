"""Outreach reads and settings: templates, agency settings, the Inbox, a job's Outreach tab,
label corrections. Queueing is in sending.py, delivery in delivery.py, webhooks in inbound.py.
"""

import uuid
from collections import defaultdict
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.candidates.normalize import normalize_phone
from app.modules.integrations.inbound_sms import InboundSms
from app.modules.jobs.models import JobOrder
from app.modules.matching.models import Match
from app.modules.outreach import agency_settings, compliance, inbound, rendering, sending
from app.modules.outreach.models import (
    Channel,
    Direction,
    MessageKind,
    MessageTemplate,
    OutreachMessage,
    OutreachThread,
    ReplyLabel,
)
from app.modules.outreach.schemas import (
    JobOutreachRow,
    JobRef,
    MessageOut,
    PersonRef,
    PreviewIn,
    PreviewOut,
    SettingsIn,
    SettingsOut,
    TemplateIn,
    TemplateOut,
    TemplateUpdateIn,
    ThreadCounts,
    ThreadDetailOut,
    ThreadListOut,
    ThreadOut,
)

THREAD_VIEWS = ("all", "needs_reply", "interested", "unread", "unknown")
MAX_THREAD_MESSAGES = 200
SAMPLE_VALUES = {
    "first_name": "Jordan",
    "job_title": "Senior Java Developer",
    "rate": "$70/hr",
    "location": "Dallas, TX (hybrid)",
}
SAMPLE_NOTE = "[A line about the candidate's matching experience]"


def _now() -> datetime:
    return datetime.now(UTC)


# --- Templates ---


def list_templates(tenant: TenantContext, channel: Channel | None) -> list[TemplateOut]:
    stmt = select(MessageTemplate).where(MessageTemplate.archived_at.is_(None))
    if channel is not None:
        stmt = stmt.where(MessageTemplate.channel == channel)
    rows = list(tenant.db.scalars(stmt.order_by(MessageTemplate.channel, MessageTemplate.name)))
    items = [TemplateOut.model_validate(row) for row in rows]
    for ch in (channel,) if channel else tuple(Channel):
        if not any(row.channel is ch and row.is_default for row in rows):
            text = sending.built_in(ch)
            name = "Standard text" if ch is Channel.SMS else "Standard email"
            items.insert(
                0,
                TemplateOut(
                    id=None,
                    name=name,
                    channel=ch,
                    subject=text.subject,
                    body=text.body,
                    is_default=True,
                    built_in=True,
                ),
            )
    return items


def _check_template(channel: Channel, subject: str | None, body: str) -> None:
    problems = rendering.template_problems(channel, subject, body)
    if problems:
        raise DomainError(" ".join(problems))


def _clear_default(db: Session, channel: Channel, keep: uuid.UUID) -> None:
    for row in db.scalars(
        select(MessageTemplate).where(
            MessageTemplate.channel == channel,
            MessageTemplate.is_default,
            MessageTemplate.id != keep,
        )
    ):
        row.is_default = False


def create_template(tenant: TenantContext, data: TemplateIn) -> MessageTemplate:
    subject = (data.subject or "").strip() or None if data.channel is Channel.EMAIL else None
    _check_template(data.channel, subject, data.body)
    row = MessageTemplate(
        id=uuid.uuid4(),
        name=data.name.strip(),
        channel=data.channel,
        subject=subject,
        body=data.body.strip(),
        is_default=data.is_default,
        created_by_user_id=tenant.user_id,
    )
    tenant.db.add(row)
    if data.is_default:
        _clear_default(tenant.db, data.channel, row.id)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="message_template.created",
        entity_type="message_template",
        entity_id=row.id,
        metadata={"channel": data.channel},
    )
    tenant.db.commit()
    return row


def _template(db: Session, template_id: uuid.UUID) -> MessageTemplate:
    row = db.scalar(
        select(MessageTemplate).where(
            MessageTemplate.id == template_id, MessageTemplate.archived_at.is_(None)
        )
    )
    if row is None:
        raise NotFoundError("Template not found.")
    return row


def update_template(
    tenant: TenantContext, template_id: uuid.UUID, data: TemplateUpdateIn
) -> MessageTemplate:
    row = _template(tenant.db, template_id)
    fields = data.model_dump(exclude_unset=True)
    if "name" in fields and data.name:
        row.name = data.name.strip()
    if "subject" in fields and row.channel is Channel.EMAIL:
        row.subject = (data.subject or "").strip() or None
    if "body" in fields and data.body:
        row.body = data.body.strip()
    _check_template(row.channel, row.subject, row.body)
    if data.is_default is not None:
        row.is_default = data.is_default
        if data.is_default:
            _clear_default(tenant.db, row.channel, row.id)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="message_template.updated",
        entity_type="message_template",
        entity_id=row.id,
        metadata={"fields": sorted(fields)},
    )
    tenant.db.commit()
    return row


def archive_template(tenant: TenantContext, template_id: uuid.UUID) -> None:
    row = _template(tenant.db, template_id)
    row.archived_at, row.is_default = _now(), False
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="message_template.archived",
        entity_type="message_template",
        entity_id=row.id,
    )
    tenant.db.commit()


def preview(tenant: TenantContext, data: PreviewIn) -> PreviewOut:
    problems = rendering.template_problems(data.channel, data.subject, data.body)
    ctx = sending.sender(tenant.db, tenant.agency_id, tenant.user_id)
    vals = sending.values(ctx, None, None) | SAMPLE_VALUES
    if data.job_id is not None:
        job = tenant.db.get(JobOrder, data.job_id)
        if job is None:
            raise NotFoundError("Job not found.")
        vals |= {k: v for k, v in sending.values(ctx, job, None).items() if v}
    try:
        subject = rendering.render(data.subject, vals) if data.subject else None
        body = rendering.render(data.body, vals)
    except rendering.MissingValueError as exc:
        return PreviewOut(
            subject=None, body="", problems=[*problems, f"No value for {{{{{exc.variable}}}}}."]
        )
    body = rendering.fill_note(body, SAMPLE_NOTE)
    if data.channel is Channel.SMS:
        body = rendering.sms_body(body, ctx.agency.name, first_in_thread=True)
    return PreviewOut(subject=subject, body=body, problems=problems)


# --- Settings ---


def settings_view(tenant: TenantContext) -> SettingsOut:
    agency = tenant.db.get(Agency, tenant.agency_id)
    assert agency is not None
    stored = agency_settings.load(agency)
    config = get_settings()
    return SettingsOut(
        sms_number=agency.sms_from_number,
        **stored.model_dump(),
        sms_backend=config.sms_backend,
        email_backend=config.email_backend,
        sms_ready=agency.sms_from_number is not None,
        email_ready=bool(stored.postal_address),
    )


def update_settings(tenant: TenantContext, data: SettingsIn) -> SettingsOut:
    db = tenant.db
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    assert agency is not None
    fields = data.model_dump(exclude_unset=True)
    if "sms_number" in fields:
        number = normalize_phone(data.sms_number) if data.sms_number else None
        if data.sms_number and not (number and compliance.US_NUMBER.fullmatch(number)):
            raise DomainError(
                "Enter the texting number as a US phone number, e.g. +1 512 555 0100."
            )
        agency.sms_from_number = number
    stored = agency_settings.load(agency).model_dump()
    for key in (
        "postal_address",
        "quiet_start_hour",
        "quiet_end_hour",
        "daily_limit",
        "weekly_limit",
    ):
        if key in fields:
            value = fields[key]
            stored[key] = (value or "").strip() or None if key == "postal_address" else value
    try:
        agency_settings.store(agency, agency_settings.OutreachSettings.model_validate(stored))
    except ValueError as exc:
        raise DomainError(str(exc).splitlines()[-1]) from None
    log_activity(
        db,
        actor=tenant.actor,
        action="agency.outreach_settings_updated",
        entity_type="agency",
        entity_id=agency.id,
        metadata={"fields": sorted(fields)},
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("That number is already used by another agency.") from None
    return settings_view(tenant)


# --- Inbox ---


def _people(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, PersonRef]:
    if not ids:
        return {}
    rows = db.execute(select(Candidate.id, Candidate.full_name).where(Candidate.id.in_(ids)))
    return {cid: PersonRef(id=cid, full_name=name) for cid, name in rows}


def _jobs(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, JobRef]:
    if not ids:
        return {}
    rows = db.execute(select(JobOrder.id, JobOrder.title).where(JobOrder.id.in_(ids)))
    return {jid: JobRef(id=jid, title=title) for jid, title in rows}


def _threads_out(db: Session, threads: list[OutreachThread]) -> list[ThreadOut]:
    ids = [t.id for t in threads]
    last: dict[uuid.UUID, OutreachMessage] = {}
    if ids:
        newest = (
            select(OutreachMessage.thread_id, func.max(OutreachMessage.created_at).label("at"))
            .where(OutreachMessage.thread_id.in_(ids))
            .group_by(OutreachMessage.thread_id)
            .subquery()
        )
        for message in db.scalars(
            select(OutreachMessage).join(
                newest,
                (OutreachMessage.thread_id == newest.c.thread_id)
                & (OutreachMessage.created_at == newest.c.at),
            )
        ):
            last[message.thread_id] = message
    job_ids: set[uuid.UUID] = {m.job_id for m in last.values() if m.job_id}
    people = _people(db, {t.candidate_id for t in threads if t.candidate_id})
    jobs = _jobs(db, job_ids)
    items = []
    for thread in threads:
        message = last.get(thread.id)
        items.append(
            ThreadOut(
                id=thread.id,
                channel=thread.channel,
                address=thread.address,
                candidate=people.get(thread.candidate_id) if thread.candidate_id else None,
                job=jobs.get(message.job_id) if message and message.job_id else None,
                last_message_at=thread.last_message_at,
                unread_count=thread.unread_count,
                needs_reply=thread.needs_reply,
                last_label=thread.last_label,
                preview=message.body[:160] if message else None,
                last_direction=message.direction if message else None,
            )
        )
    return items


def list_threads(
    tenant: TenantContext, *, view: str, channel: Channel | None, limit: int, offset: int
) -> ThreadListOut:
    db = tenant.db
    base = select(OutreachThread).where(OutreachThread.last_message_at.is_not(None))
    if channel is not None:
        base = base.where(OutreachThread.channel == channel)
    filters = {
        "needs_reply": OutreachThread.needs_reply,
        "interested": OutreachThread.last_label == ReplyLabel.INTERESTED,
        "unread": OutreachThread.unread_count > 0,
        "unknown": OutreachThread.candidate_id.is_(None),
    }
    stmt = base.where(filters[view]) if view in filters else base

    def count(where: object = None) -> int:
        query = base if where is None else base.where(where)  # type: ignore[arg-type]
        return db.scalar(select(func.count()).select_from(query.subquery())) or 0

    counts = ThreadCounts(
        all=count(),
        needs_reply=count(filters["needs_reply"]),
        interested=count(filters["interested"]),
        unread=count(filters["unread"]),
    )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    threads = list(
        db.scalars(
            stmt.order_by(OutreachThread.last_message_at.desc(), OutreachThread.id)
            .limit(limit)
            .offset(offset)
        )
    )
    return ThreadListOut(items=_threads_out(db, threads), total=total, counts=counts)


def thread_detail(tenant: TenantContext, thread_id: uuid.UUID) -> ThreadDetailOut:
    db = tenant.db
    thread = db.get(OutreachThread, thread_id)
    if thread is None:
        raise NotFoundError("Conversation not found.")
    messages = list(
        db.scalars(
            select(OutreachMessage)
            .where(OutreachMessage.thread_id == thread.id)
            .order_by(OutreachMessage.created_at.desc())
            .limit(MAX_THREAD_MESSAGES)
        )
    )[::-1]
    ctx = sending.sender(db, tenant.agency_id, tenant.user_id)
    candidate = db.get(Candidate, thread.candidate_id) if thread.candidate_id else None
    kind = (
        MessageKind.REPLY
        if compliance.recently_wrote(db, thread.id, _now())
        else MessageKind.OUTREACH
    )
    verdict = compliance.check(
        db,
        agency=ctx.agency,
        settings=ctx.settings,
        channel=thread.channel,
        address=thread.address,
        candidate=candidate,
        kind=kind,
    )
    opted_out = compliance.active_suppression(db, thread.channel, thread.address) is not None
    return ThreadDetailOut(
        thread=_threads_out(db, [thread])[0],
        messages=[MessageOut.model_validate(m) for m in messages],
        jobs=list(_jobs(db, {m.job_id for m in messages if m.job_id}).values()),
        opted_out=opted_out,
        reply_block=sending.BLOCK_TEXT[verdict.block] if verdict.block else None,
    )


def mark_read(tenant: TenantContext, thread_id: uuid.UUID) -> None:
    db = tenant.db
    thread = db.scalar(
        select(OutreachThread).where(OutreachThread.id == thread_id).with_for_update()
    )
    if thread is None:
        raise NotFoundError("Conversation not found.")
    if thread.unread_count == 0:
        return
    thread.unread_count = 0
    log_activity(
        db,
        actor=tenant.actor,
        action="outreach_thread.read",
        entity_type="outreach_thread",
        entity_id=thread.id,
    )
    db.commit()


def set_label(tenant: TenantContext, message_id: uuid.UUID, label: ReplyLabel) -> OutreachMessage:
    db = tenant.db
    message = db.scalar(
        select(OutreachMessage).where(OutreachMessage.id == message_id).with_for_update()
    )
    if message is None:
        raise NotFoundError("Message not found.")
    if message.label is not label:
        inbound.relabel(db, message, label, tenant.user_id)
        db.commit()
    return message


def candidate_threads(tenant: TenantContext, candidate_id: uuid.UUID) -> list[ThreadOut]:
    db = tenant.db
    if db.get(Candidate, candidate_id) is None:
        raise NotFoundError("Candidate not found.")
    threads = list(
        db.scalars(
            select(OutreachThread)
            .where(
                OutreachThread.candidate_id == candidate_id,
                OutreachThread.last_message_at.is_not(None),
            )
            .order_by(OutreachThread.last_message_at.desc())
        )
    )
    return _threads_out(db, threads)


def job_outreach(tenant: TenantContext, job_id: uuid.UUID) -> list[JobOutreachRow]:
    """One row per candidate contacted about the job: the latest message we sent, their
    latest reply's label, and how many replies."""
    db = tenant.db
    if db.get(JobOrder, job_id) is None:
        raise NotFoundError("Job not found.")
    messages = list(
        db.scalars(
            select(OutreachMessage)
            .where(OutreachMessage.job_id == job_id, OutreachMessage.candidate_id.is_not(None))
            .order_by(OutreachMessage.created_at)
        )
    )
    by_candidate: dict[uuid.UUID, list[OutreachMessage]] = defaultdict(list)
    for message in messages:
        assert message.candidate_id is not None
        by_candidate[message.candidate_id].append(message)
    people = _people(db, set(by_candidate))
    match_ids = dict(
        db.execute(
            select(Match.candidate_id, Match.id).where(
                Match.job_id == job_id, Match.candidate_id.in_(by_candidate)
            )
        ).all()
    )
    rows = []
    for candidate_id, items in by_candidate.items():
        sent = [m for m in items if m.direction is Direction.OUTBOUND]
        replies = [m for m in items if m.direction is Direction.INBOUND]
        latest = (sent or items)[-1]
        labelled = [m.label for m in replies if m.label]
        rows.append(
            JobOutreachRow(
                candidate=people[candidate_id],
                match_id=match_ids.get(candidate_id),
                thread_id=latest.thread_id,
                channel=latest.channel,
                status=latest.status,
                block_reason=latest.block_reason,
                label=labelled[-1] if labelled else None,
                last_message_at=items[-1].created_at,
                replies=len(replies),
            )
        )
    return sorted(rows, key=lambda r: r.last_message_at, reverse=True)


# --- Development ---


def simulate_sms(tenant: TenantContext, from_number: str, body: str) -> None:
    """Pretend a candidate texted the agency (console SMS backend, never in production)."""
    config = get_settings()
    if config.environment == "production" or config.sms_backend != "console":
        raise NotFoundError("Not found.")
    number = normalize_phone(from_number)
    if not number:
        raise DomainError("Enter a phone number.")
    agency = tenant.db.get(Agency, tenant.agency_id)
    to = (agency.sms_from_number if agency else None) or "+15550000000"
    tenant.db.rollback()
    sms = InboundSms(f"dev-{uuid.uuid4().hex}", number, to, body, 0)
    inbound.receive_sms(sms, agency_id=tenant.agency_id)
