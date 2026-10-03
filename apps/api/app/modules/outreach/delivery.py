"""Sending a queued message (Celery task body) and releasing texts held for quiet hours.

1. In a transaction: lock the message, check consent, opt-outs, limits and quiet hours again
   (a STOP may have arrived since it was queued), and claim it (`sending`).
2. Outside any transaction: write the AI's personal note, then call the provider.
3. In a transaction: record the result, the match's contact and the candidate's
   last_contacted_at.

A message stuck in `sending` (the worker died mid-send) is marked failed by the dispatcher and
never sent again, so a candidate can't get the same text twice.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import formataddr

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.tenancy import cross_tenant_lookup_all, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate
from app.modules.integrations.email_sender import (
    EmailDeliveryError,
    EmailMessage,
    EmailRejectedError,
    get_email_sender,
)
from app.modules.integrations.sms_sender import (
    UNSUBSCRIBED_CODE,
    SmsDeliveryError,
    SmsMessage,
    SmsRejectedError,
    get_sms_sender,
)
from app.modules.jobs.models import JobOrder
from app.modules.matching.models import ContactChannel, Match, MatchStatus
from app.modules.outreach import compliance, personalize, rendering
from app.modules.outreach.models import (
    Channel,
    Direction,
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
    note_input: personalize.NoteInput | None


def _claim(agency_id: uuid.UUID, message_id: uuid.UUID) -> Outgoing | None:
    with tenant_session(agency_id) as db:
        message = _locked(db, message_id)
        if message is None or message.status is not MessageStatus.QUEUED:
            return None
        ctx = sender(db, agency_id, message.sent_by_user_id)
        candidate = db.get(Candidate, message.candidate_id) if message.candidate_id else None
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
        job = db.get(JobOrder, message.job_id) if message.job_id else None
        note_input = None
        if message.personalize and job is not None and candidate is not None:
            note_input = personalize.note_input(db, job, candidate.id)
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
            note_input=note_input,
        )
        db.commit()
    return outgoing


def compose(out: Outgoing, note: str | None) -> tuple[str, EmailMessage | SmsMessage]:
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
    email = EmailMessage(
        to=out.to,
        subject=out.subject or f"Message from {out.agency_name}",
        text=text,
        from_address=formataddr(
            (f"{out.from_name} at {out.agency_name}", settings.outreach_email_from)
        ),
        reply_to=f"reply+{out.reply_token}@{domain}" if out.reply_token else None,
        headers={
            "List-Unsubscribe": f"<mailto:unsubscribe+{out.public_token}@{domain}>, <{one_click}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
    )
    return body, email


def _deliver(payload: EmailMessage | SmsMessage) -> str | None:
    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            if isinstance(payload, SmsMessage):
                return get_sms_sender().send(payload)
            return get_email_sender().send(payload)
        except (SmsDeliveryError, EmailDeliveryError):
            if attempt == len(RETRY_DELAYS):
                raise
            time.sleep(RETRY_DELAYS[attempt])
    return None  # pragma: no cover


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
    match.status = MatchStatus.CONTACTED
    match.rejection_reason, match.rejection_note = None, None
    match.contact_channel = ContactChannel(message.channel.value)
    match.contacted_at = now
    if message.sent_by_user_id:
        match.decided_by_user_id, match.decided_at = message.sent_by_user_id, now


def send_message(agency_id: uuid.UUID, message_id: uuid.UUID) -> None:
    out = _claim(agency_id, message_id)
    if out is None:
        return
    note = personalize.write_note(out.note_input, out.channel) if out.note_input else None
    body, payload = compose(out, note.text if note else None)
    error, provider_id, rejected_code = None, None, None
    try:
        provider_id = _deliver(payload)
    except SmsRejectedError as exc:
        error, rejected_code = str(exc), exc.code
    except (EmailRejectedError, SmsDeliveryError, EmailDeliveryError) as exc:
        error = str(exc)
    now = _now()
    with tenant_session(agency_id) as db:
        message = _locked(db, message_id)
        if message is None:
            return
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
            message.from_address = (
                payload.sender if isinstance(payload, SmsMessage) else payload.from_address
            )
            thread = db.get(OutreachThread, message.thread_id)
            if thread is not None:
                thread.last_message_at = now
            record_contact(db, message, now)
            _log(db, message, "sent", personalized=note is not None)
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
            elif message.status is MessageStatus.SENDING:
                message.status = MessageStatus.FAILED
                message.error = "Sending didn't finish. It wasn't retried, so nobody gets it twice."
                _log(db, message, "failed", error="stuck")
            db.commit()
    return len(rows)
