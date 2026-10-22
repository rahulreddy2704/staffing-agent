"""Sending a queued message (Celery task body) and releasing texts held for quiet hours.

1. Outside any transaction: write the AI's personal note (seconds; nothing is claimed yet).
2. In a transaction: lock the message, check consent, opt-outs, limits and quiet hours again
   (a STOP may have arrived since it was queued), and claim it (`sending`).
3. Outside any transaction: check opt-outs once more, then call the provider. Only failures
   where the provider certainly didn't take the message are retried, each after another
   opt-out check.
4. In a transaction: record the result, the match's contact and the candidate's
   last_contacted_at (or `blocked` when an opt-out arrived during the send).

A message stuck in `sending` (the worker died mid-send) is marked failed by the dispatcher and
never sent again, so a candidate can't get the same text twice.

Email goes from the recruiter's own mailbox when they connected one (BS5, Settings → Mailbox),
otherwise from OUTREACH_EMAIL_FROM under their name. Either way Reply-To is the message's
reply+<token>@ address, so the candidate's answer lands in the Inbox.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import formataddr, make_msgid

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.tenancy import cross_tenant_lookup_all, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.billing import usage
from app.modules.candidates.models import Candidate
from app.modules.integrations import smtp_sender
from app.modules.integrations.email_sender import (
    EmailDeliveryError,
    EmailMessage,
    EmailRejectedError,
    EmailUncertainError,
    get_email_sender,
)
from app.modules.integrations.errors import (
    DeliveryUncertainError,
    IntegrationError,
    ServiceUnavailableError,
)
from app.modules.integrations.sms_sender import (
    UNSUBSCRIBED_CODE,
    SmsDeliveryError,
    SmsMessage,
    SmsRejectedError,
    SmsUncertainError,
    get_sms_sender,
)
from app.modules.jobs.models import JobOrder
from app.modules.mailboxes.service import get_mailbox, smtp_config
from app.modules.matching.models import ContactChannel, Match, MatchStatus
from app.modules.outreach import compliance, personalize, rendering
from app.modules.outreach.models import (
    BlockReason,
    Channel,
    Direction,
    MessageKind,
    MessageStatus,
    OutreachMessage,
    OutreachThread,
    SuppressionReason,
)
from app.modules.outreach.sending import enqueue_send, sender

logger = logging.getLogger(__name__)

RETRY_DELAYS = (1.0, 3.0)
DISPATCH_LIMIT = 200


def _now() -> datetime:
    return datetime.now(UTC)


def _locked(db: Session, message_id: uuid.UUID) -> OutreachMessage | None:
    return db.scalar(
        select(OutreachMessage)
        .where(OutreachMessage.id == message_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _log(db: Session, message: OutreachMessage, action: str, **extra: object) -> None:
    log_activity(
        db,
        actor=Actor.system(),
        action=f"outreach_message.{action}",
        entity_type="outreach_message",
        entity_id=message.id,
        metadata={
            "channel": message.channel,
            "job_id": message.job_id,
            "candidate_id": message.candidate_id,
            **extra,
        },
    )


@dataclass(frozen=True, slots=True)
class Mailbox:
    """The sending recruiter's own mailbox (BS5), with its decrypted SMTP settings."""

    config: smtp_sender.SmtpConfig
    from_email: str
    from_name: str | None


@dataclass(frozen=True, slots=True)
class MailboxEmail:
    config: smtp_sender.SmtpConfig
    email: smtp_sender.OutgoingEmail


Payload = EmailMessage | SmsMessage | MailboxEmail


@dataclass(frozen=True, slots=True)
class Outgoing:
    channel: Channel
    to: str
    sender_number: str | None
    agency_name: str
    from_name: str
    subject: str | None
    body: str
    first_in_thread: bool
    public_token: str
    reply_token: str | None
    postal_address: str | None
    mailbox: Mailbox | None = None


class _OptedOut(Exception):
    """A STOP or unsubscribe arrived after the message was claimed."""


def _mailbox(db: Session, user_id: uuid.UUID | None) -> Mailbox | None:
    """The recruiter's connected mailbox, or None to send from the outreach address. A
    mailbox that can't be read falls back, and says why on the recruiter's mailbox page."""
    row = get_mailbox(db, user_id) if user_id else None
    if row is None:
        return None
    try:
        config = smtp_config(row)
    except DomainError as exc:
        row.last_error = f"Outreach email went from the outreach address: {exc.message}"[:1000]
        return None
    return Mailbox(config, row.from_email, row.from_name)


@dataclass(frozen=True, slots=True)
class _Pending:
    channel: Channel
    note_input: personalize.NoteInput | None


def _pending(agency_id: uuid.UUID, message_id: uuid.UUID) -> _Pending | None:
    """Before the claim: is the message still waiting, and what does the AI note read? The
    AI call happens before the claim, so a STOP that arrives during it still wins."""
    with tenant_session(agency_id) as db:
        message = db.get(OutreachMessage, message_id)
        if message is None or message.status is not MessageStatus.QUEUED:
            return None
        if not (message.personalize and message.job_id and message.candidate_id):
            return _Pending(message.channel, None)
        # No AI call for a message the claim will hold or block; it's written on release.
        ctx = sender(db, agency_id, message.sent_by_user_id)
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=message.channel,
            address=message.to_address,
            candidate=db.get(Candidate, message.candidate_id),
            kind=message.kind,
            exclude_message=message.id,
        )
        if verdict.block is not None or verdict.send_after is not None:
            return _Pending(message.channel, None)
        job = db.get(JobOrder, message.job_id)
        if job is None:
            return _Pending(message.channel, None)
        return _Pending(message.channel, personalize.note_input(db, job, message.candidate_id))


def _twin_in_flight(db: Session, message: OutreachMessage) -> bool:
    """An earlier message to the same candidate about the same job on the same channel that
    hasn't gone out yet: a double click or two recruiters at once. Only the earlier one sends,
    so the candidate doesn't get the same text twice. Follow-ups after it went out are fine."""
    if message.kind is not MessageKind.OUTREACH or not message.candidate_id or not message.job_id:
        return False
    return (
        db.scalar(
            select(OutreachMessage.id)
            .where(
                OutreachMessage.id != message.id,
                OutreachMessage.candidate_id == message.candidate_id,
                OutreachMessage.job_id == message.job_id,
                OutreachMessage.channel == message.channel,
                OutreachMessage.direction == Direction.OUTBOUND,
                OutreachMessage.kind == MessageKind.OUTREACH,
                OutreachMessage.status.in_((MessageStatus.QUEUED, MessageStatus.SENDING)),
                tuple_(OutreachMessage.created_at, OutreachMessage.id)
                < tuple_(message.created_at, message.id),
            )
            .limit(1)
        )
        is not None
    )


def _claim(agency_id: uuid.UUID, message_id: uuid.UUID) -> Outgoing | None:
    with tenant_session(agency_id) as db:
        message = _locked(db, message_id)
        if message is None or message.status is not MessageStatus.QUEUED:
            return None
        ctx = sender(db, agency_id, message.sent_by_user_id)
        candidate = db.get(Candidate, message.candidate_id) if message.candidate_id else None
        if _twin_in_flight(db, message):
            message.status, message.block_reason = (
                MessageStatus.BLOCKED,
                BlockReason.ALREADY_CONTACTED,
            )
            _log(db, message, "blocked", reason=BlockReason.ALREADY_CONTACTED)
            db.commit()
            return None
        verdict = compliance.check(
            db,
            agency=ctx.agency,
            settings=ctx.settings,
            channel=message.channel,
            address=message.to_address,
            candidate=candidate,
            kind=message.kind,
            exclude_message=message.id,
        )
        if verdict.block is not None:
            message.status, message.block_reason = MessageStatus.BLOCKED, verdict.block
            _log(db, message, "blocked", reason=verdict.block)
            db.commit()
            return None
        if verdict.send_after is not None:
            message.status, message.send_after = MessageStatus.SCHEDULED, verdict.send_after
            _log(db, message, "scheduled", send_after=verdict.send_after)
            db.commit()
            return None
        thread = db.get(OutreachThread, message.thread_id)
        assert thread is not None
        first = not db.scalar(
            select(OutreachMessage.id)
            .where(
                OutreachMessage.thread_id == thread.id,
                OutreachMessage.direction == Direction.OUTBOUND,
                OutreachMessage.status.in_((MessageStatus.SENT, MessageStatus.DELIVERED)),
            )
            .limit(1)
        )
        message.status = MessageStatus.SENDING
        _log(db, message, "sending")
        outgoing = Outgoing(
            channel=message.channel,
            to=message.to_address,
            sender_number=ctx.agency.sms_from_number,
            agency_name=ctx.agency.name,
            from_name=ctx.user_name or ctx.agency.name,
            subject=message.subject,
            body=message.body,
            first_in_thread=first,
            public_token=thread.public_token,
            reply_token=message.reply_token,
            postal_address=ctx.settings.postal_address,
            mailbox=(
                _mailbox(db, message.sent_by_user_id) if message.channel is Channel.EMAIL else None
            ),
        )
        db.commit()
    return outgoing


def compose(out: Outgoing, note: str | None) -> tuple[str, Payload]:
    settings = get_settings()
    body = rendering.fill_note(out.body, note)
    if out.channel is Channel.SMS:
        body = rendering.sms_body(body, out.agency_name, first_in_thread=out.first_in_thread)
        callback = None
        if settings.inbound_sms_secret is not None:
            secret = settings.inbound_sms_secret.get_secret_value()
            callback = f"{settings.api_public_url}/api/v1/inbound/sms-status/{secret}"
        assert out.sender_number is not None
        return body, SmsMessage(out.to, out.sender_number, body, callback)
    domain = settings.inbound_email_domain
    page = f"{settings.web_app_url.rstrip('/')}/u/{out.public_token}"
    one_click = f"{settings.api_public_url}/api/v1/unsubscribe/{out.public_token}"
    text = body + rendering.email_footer(out.agency_name, out.postal_address or "", page)
    subject = out.subject or f"Message from {out.agency_name}"
    reply_to = f"reply+{out.reply_token}@{domain}" if out.reply_token else None
    headers = {
        "List-Unsubscribe": f"<mailto:unsubscribe+{out.public_token}@{domain}>, <{one_click}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    if out.mailbox is not None:
        own = smtp_sender.OutgoingEmail(
            from_email=out.mailbox.from_email,
            from_name=out.mailbox.from_name or out.from_name,
            to=out.to,
            cc=None,
            subject=subject,
            text=text,
            message_id=make_msgid(domain=out.mailbox.from_email.rpartition("@")[2] or None),
            reply_to=reply_to,
            headers=tuple(headers.items()),
        )
        return body, MailboxEmail(out.mailbox.config, own)
    email = EmailMessage(
        to=out.to,
        subject=subject,
        text=text,
        from_address=formataddr(
            (f"{out.from_name} at {out.agency_name}", settings.outreach_email_from)
        ),
        reply_to=reply_to,
        headers=headers,
    )
    return body, email


def _from_address(payload: Payload) -> str | None:
    if isinstance(payload, SmsMessage):
        return payload.sender
    if isinstance(payload, MailboxEmail):
        return formataddr((payload.email.from_name or "", payload.email.from_email))
    return payload.from_address


def _opted_out(agency_id: uuid.UUID, channel: Channel, address: str) -> bool:
    with tenant_session(agency_id) as db:
        return compliance.active_suppression(db, channel, address) is not None


def _deliver(agency_id: uuid.UUID, out: Outgoing, payload: Payload) -> str | None:
    """Checks opt-outs again right before each attempt. Retries only failures where the
    provider certainly didn't take the message; a maybe-sent message is never sent again."""
    for attempt in range(len(RETRY_DELAYS) + 1):
        if _opted_out(agency_id, out.channel, out.to):
            raise _OptedOut
        try:
            if isinstance(payload, SmsMessage):
                return get_sms_sender().send(payload)
            if isinstance(payload, MailboxEmail):
                smtp_sender.get_smtp_transport().send(payload.config, payload.email)
                return payload.email.message_id
            return get_email_sender().send(payload)
        except (SmsUncertainError, EmailUncertainError, DeliveryUncertainError):
            raise
        except (SmsDeliveryError, EmailDeliveryError, ServiceUnavailableError):
            if attempt == len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])
    return None  # pragma: no cover


def _record_mailbox(
    db: Session, message: OutreachMessage, error: str | None, now: datetime
) -> None:
    """Keep the mailbox's health current, as BS5's vendor emails do."""
    mailbox = get_mailbox(db, message.sent_by_user_id) if message.sent_by_user_id else None
    if mailbox is None:
        return
    if error is None:
        mailbox.last_used_at, mailbox.verified_at, mailbox.last_error = now, now, None
    else:
        mailbox.last_error = error[:1000]


def record_contact(db: Session, message: OutreachMessage, now: datetime) -> None:
    if message.candidate_id is None:
        return
    candidate = db.get(Candidate, message.candidate_id)
    if candidate is not None:
        candidate.last_contacted_at = now
    if message.job_id is None:
        return
    match = db.scalar(
        select(Match).where(
            Match.job_id == message.job_id, Match.candidate_id == message.candidate_id
        )
    )
    if match is None:
        return
    if match.status is not MatchStatus.APPLIED:  # a later text (a start date) doesn't undo it
        match.status = MatchStatus.CONTACTED
        match.rejection_reason, match.rejection_note = None, None
    match.contact_channel = ContactChannel(message.channel.value)
    match.contacted_at = now
    if message.sent_by_user_id:
        match.decided_by_user_id, match.decided_at = message.sent_by_user_id, now


def send_message(agency_id: uuid.UUID, message_id: uuid.UUID) -> None:
    pending = _pending(agency_id, message_id)
    if pending is None:
        return
    note_input = pending.note_input
    note = personalize.write_note(note_input, pending.channel) if note_input else None
    out = _claim(agency_id, message_id)
    if out is None:
        return
    body, payload = compose(out, note.text if note else None)
    if isinstance(payload, SmsMessage):
        with tenant_session(agency_id) as db:
            segments = usage.sms_segments(body)
            if not usage.check(db, usage.SMS_SEGMENTS, segments):
                message = _locked(db, message_id)
                if message is not None:
                    message.status, message.block_reason = (
                        MessageStatus.BLOCKED,
                        BlockReason.LIMIT_REACHED,
                    )
                    _log(db, message, "blocked", reason=BlockReason.LIMIT_REACHED)
                db.commit()
                return
            usage.record(db, usage.SMS_SEGMENTS, segments)
            db.commit()
    error, provider_id, rejected_code, opted_out = None, None, None, False
    # The provider may have taken it: treated as sent (limits, "already contacted"), with a
    # note, so nobody gets it twice.
    uncertain: str | None = None
    try:
        provider_id = _deliver(agency_id, out, payload)
    except _OptedOut:
        opted_out = True
    except (SmsUncertainError, EmailUncertainError) as exc:
        uncertain = str(exc)
    except DeliveryUncertainError as exc:
        uncertain = exc.message
    except SmsRejectedError as exc:
        error, rejected_code = str(exc), exc.code
    except (EmailRejectedError, SmsDeliveryError, EmailDeliveryError) as exc:
        error = str(exc)
    except IntegrationError as exc:
        error = exc.message
    except Exception as exc:  # noqa: BLE001 - after an unknown failure it may have gone out
        logger.exception("outreach message %s: unexpected send failure", message_id)
        uncertain = f"unexpected {type(exc).__name__}"
    now = _now()
    with tenant_session(agency_id) as db:
        message = _locked(db, message_id)
        if message is None:
            return
        if opted_out:
            message.status, message.block_reason = MessageStatus.BLOCKED, BlockReason.OPTED_OUT
            _log(db, message, "blocked", reason=BlockReason.OPTED_OUT)
            db.commit()
            return
        if isinstance(payload, MailboxEmail):
            _record_mailbox(db, message, error, now)
        message.body = body
        if note is not None:
            message.personalized, message.prompt_id, message.model = (
                True,
                note.prompt_id,
                note.model,
            )
        if error is not None:
            message.status, message.error = MessageStatus.FAILED, error[:500]
            _log(db, message, "failed", error=error[:200])
            if rejected_code == UNSUBSCRIBED_CODE:
                compliance.suppress(
                    db,
                    channel=Channel.SMS,
                    address=message.to_address,
                    reason=SuppressionReason.CARRIER,
                    actor=Actor.system(),
                    message_id=message.id,
                )
        else:
            message.status, message.sent_at = MessageStatus.SENT, now
            message.provider_message_id = provider_id
            if uncertain is not None:
                message.error = f"Not confirmed: {uncertain}"[:500]
            message.from_address = _from_address(payload)
            thread = db.get(OutreachThread, message.thread_id)
            if thread is not None:
                thread.last_message_at = now
            record_contact(db, message, now)
            _log(db, message, "sent", personalized=note is not None, confirmed=uncertain is None)
        db.commit()


def dispatch_due(now: datetime | None = None) -> int:
    """Release texts whose quiet hours are over; re-queue or fail messages whose task was
    lost. Returns how many messages it handled."""
    now = now or _now()
    rows = cross_tenant_lookup_all("lookup_outreach_due", now, DISPATCH_LIMIT)
    for row in rows:
        with tenant_session(row.agency_id) as db:
            message = _locked(db, row.message_id)
            if message is None:
                continue
            if message.status is MessageStatus.SCHEDULED:
                message.status, message.send_after = MessageStatus.QUEUED, None
                _log(db, message, "released")
                enqueue_send(db, row.agency_id, message.id)
            elif message.status is MessageStatus.QUEUED:
                message.updated_at = now
                _log(db, message, "requeued")
                enqueue_send(db, row.agency_id, message.id)
            elif message.status is MessageStatus.RECEIVED:
                # A reply whose classify task was lost (the broker was down at commit).
                if message.label is None:
                    from app.modules.outreach.inbound import enqueue_classify

                    message.updated_at = now
                    _log(db, message, "requeued")
                    enqueue_classify(db, row.agency_id, message.id)
            elif message.status is MessageStatus.SENDING:
                message.status = MessageStatus.FAILED
                message.error = "Sending didn't finish. It wasn't retried, so nobody gets it twice."
                _log(db, message, "failed", error="stuck")
            db.commit()
    return len(rows)
