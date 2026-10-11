"""Outreach templates, template previews and agency settings. Contact top N is in
batches.py, queueing in sending.py, delivery in delivery.py, webhooks in inbound.py and the
Inbox in inbox.py.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.candidates.normalize import normalize_phone
from app.modules.integrations.inbound_sms import InboundSms
from app.modules.integrations.sms_sender import SmsDeliveryError, get_sms_sender
from app.modules.jobs.models import JobOrder
from app.modules.mailboxes.service import get_mailbox
from app.modules.outreach import agency_settings, compliance, inbound, rendering, sending
from app.modules.outreach.models import (
    AgencySmsNumber,
    Channel,
    MessageTemplate,
)
from app.modules.outreach.schemas import (
    PreviewIn,
    PreviewOut,
    SettingsIn,
    SettingsOut,
    TemplateIn,
    TemplateOut,
    TemplateUpdateIn,
)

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
    mailbox = get_mailbox(tenant.db, tenant.user_id)
    return SettingsOut(
        sms_number=agency.sms_from_number,
        **stored.model_dump(),
        sms_backend=config.sms_backend,
        email_backend=config.email_backend,
        sms_ready=agency.sms_from_number is not None,
        email_ready=bool(stored.postal_address),
        email_sender="mailbox" if mailbox else "platform",
        email_from=mailbox.from_email if mailbox else config.outreach_email_from,
    )


def _number_row(db: Session, number: str) -> AgencySmsNumber | None:
    return db.scalar(select(AgencySmsNumber).where(AgencySmsNumber.number == number))


def _texting_number(raw: str | None) -> str | None:
    number = normalize_phone(raw) if raw else None
    if raw and not (number and compliance.US_NUMBER.fullmatch(number)):
        raise DomainError("Enter the texting number as a US phone number, e.g. +1 512 555 0100.")
    return number


def _check_owned(number: str) -> None:
    """Twilio must own the number. Called before the agency row is locked (it's an API call)."""
    try:
        owned = get_sms_sender().owns_number(number)
    except SmsDeliveryError:
        raise DomainError("Couldn't check the number with Twilio. Try again.") from None
    if not owned:
        support = get_settings().support_email
        who = f"support ({support})" if support else "support"
        raise DomainError(
            f"That number isn't on StaffPilot's Twilio account. Ask {who} to add it first."
        )


def _change_number(db: Session, agency: Agency, number: str | None) -> None:
    """Switch the texting number. The old one keeps routing replies (and STOPs) here, and a
    number one agency used can never be claimed by another."""
    now = _now()
    if agency.sms_from_number:
        old = _number_row(db, agency.sms_from_number)
        if old is None:
            db.add(AgencySmsNumber(number=agency.sms_from_number, released_at=now))
        else:
            old.released_at = now
    if number is not None:
        row = _number_row(db, number)
        if row is None:
            db.add(AgencySmsNumber(number=number))
        else:
            row.released_at = None
    agency.sms_from_number = number
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ConflictError("That number is already used by another agency.") from None


def update_settings(tenant: TenantContext, data: SettingsIn) -> SettingsOut:
    db = tenant.db
    fields = data.model_dump(exclude_unset=True)
    number = _texting_number(data.sms_number) if "sms_number" in fields else None
    current = db.scalar(select(Agency.sms_from_number).where(Agency.id == tenant.agency_id))
    if "sms_number" in fields and number is not None and number != current:
        _check_owned(number)
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    assert agency is not None
    if "sms_number" in fields and number != agency.sms_from_number:
        if agency.sms_from_number != current:  # someone changed it while Twilio answered
            raise ConflictError("The texting number just changed. Reload and try again.")
        _change_number(db, agency, number)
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
