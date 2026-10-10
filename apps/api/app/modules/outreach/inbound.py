"""Incoming texts, delivery updates, email replies and unsubscribes. No HTTP here.

- The agency is found before the tenant is known, through SECURITY DEFINER lookups: the
  number a text was sent to (lookup_sms_number), an email's reply+<token>@ address
  (lookup_reply_address), or an unsubscribe link (lookup_outreach_link).
- STOP / START / HELP are acted on in the same transaction that stores the text, before the
  webhook answers. Other replies are classified by a Celery task seconds later.
- The same provider message id is never stored twice (providers retry deliveries).
"""

import logging
import re
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import run_after_commit
from app.core.errors import DomainError, NotFoundError
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.integrations.inbound_email import InboundEmail
from app.modules.integrations.inbound_sms import InboundSms, SmsStatusUpdate
from app.modules.matching.models import Match, MatchResponse
from app.modules.outreach import compliance
from app.modules.outreach.classify import Classified
from app.modules.outreach.models import (
    Channel,
    ContactSuppression,
    Direction,
    LabelSource,
    MessageKind,
    MessageStatus,
    OutreachMessage,
    OutreachThread,
    ReplyLabel,
    SuppressionReason,
)
from app.modules.outreach.sending import last_job, thread_for

logger = logging.getLogger(__name__)

_TOKEN = r"([0-9a-f]{32})"
NEEDS_REPLY = frozenset({ReplyLabel.INTERESTED, ReplyLabel.QUESTION, ReplyLabel.OTHER})
_QUOTE_START = re.compile(r"^(On .+ wrote:|-{2,} ?Original Message|From: .+)$", re.I)


class Outcome(StrEnum):
    STORED = "stored"
    DUPLICATE = "duplicate"
    IGNORED = "ignored"
    UPDATED = "updated"
    UNSUBSCRIBED = "unsubscribed"


def _now() -> datetime:
    return datetime.now(UTC)


INBOUND_ID = "uq_outreach_messages_inbound_provider_id"


def _duplicate(exc: IntegrityError) -> bool:
    """The provider's retry raced the first delivery. Any other clash (two different texts
    creating the same thread or opt-out at once) re-raises, so the provider retries it."""
    diag = getattr(exc.orig, "diag", None)
    return getattr(diag, "constraint_name", None) == INBOUND_ID


def _candidate_for(db: Session, channel: Channel, address: str) -> Candidate | None:
    column = Candidate.phones if channel is Channel.SMS else Candidate.emails
    return db.scalar(
        select(Candidate)
        .where(column.contains([address]))
        .order_by(Candidate.last_contacted_at.desc().nulls_last(), Candidate.created_at.desc())
        .limit(1)
    )


def enqueue_classify(db: Session, agency_id: uuid.UUID, message_id: uuid.UUID) -> None:
    from app.modules.outreach.tasks import classify_message

    args = (str(agency_id), str(message_id))
    run_after_commit(db, lambda: classify_message.delay(*args))


def apply_label(
    db: Session,
    message: OutreachMessage,
    result: Classified,
    *,
    actor: Actor,
) -> None:
    """Store the label and act on it: needs-reply, the match's response, opt-outs."""
    message.label, message.label_source = result.label, result.source
    message.label_confidence, message.label_reason = result.confidence, result.reason[:200]
    if result.prompt_id:
        message.prompt_id, message.model = result.prompt_id, result.model
    thread = db.get(OutreachThread, message.thread_id)
    assert thread is not None
    thread.last_label = result.label
    thread.needs_reply = result.label in NEEDS_REPLY
    if message.job_id and message.candidate_id and result.label.value in MatchResponse:
        match = db.scalar(
            select(Match).where(
                Match.job_id == message.job_id, Match.candidate_id == message.candidate_id
            )
        )
        if match is not None:
            match.response, match.responded_at = MatchResponse(result.label.value), _now()
    reason = None
    if result.label is ReplyLabel.OPT_OUT:
        keyword = result.source is LabelSource.KEYWORD
        reason = SuppressionReason.STOP if keyword else SuppressionReason.OPT_OUT_REPLY
    elif result.label is ReplyLabel.WRONG_NUMBER:
        reason = SuppressionReason.WRONG_NUMBER
    if reason is not None:
        for address in _addresses(thread, message):
            compliance.suppress(
                db,
                channel=message.channel,
                address=address,
                reason=reason,
                actor=actor,
                message_id=message.id,
            )
    if result.label is ReplyLabel.INTERESTED:
        from app.modules.prescreen.links import offer  # prescreen sends through outreach

        offer(db, message, actor=actor)
    log_activity(
        db,
        actor=actor,
        action="outreach_message.classified",
        entity_type="outreach_message",
        entity_id=message.id,
        metadata={
            "label": result.label,
            "source": result.source,
            "job_id": message.job_id,
            "candidate_id": message.candidate_id,
        },
    )


def _addresses(thread: OutreachThread, message: OutreachMessage) -> list[str]:
    """Where an opt-out applies: the address we write to (the thread's), plus the address an
    email reply came from when that's another one (an alias or a forward)."""
    addresses = [thread.address]
    sender = (message.from_address or "").strip().lower()
    if message.channel is Channel.EMAIL and sender and sender != thread.address:
        addresses.append(sender)
    return addresses


def _keyword_label(db: Session, channel: Channel, address: str, body: str) -> Classified | None:
    word = compliance.keyword(body)
    blocked = compliance.active_suppression(db, channel, address) is not None
    # A bare YES re-subscribes only a blocked phone number (CTIA), never an email address.
    yes = channel is Channel.SMS and blocked and body.strip().lower().strip(".!") == "yes"
    if word == "start" or yes:
        compliance.lift(
            db, channel=channel, address=address, actor=Actor.system(), by_candidate=True
        )
        return Classified(ReplyLabel.OPT_IN, 1.0, LabelSource.KEYWORD, "Texted START.")
    if word == "stop":
        return Classified(ReplyLabel.OPT_OUT, 1.0, LabelSource.KEYWORD, "Asked to stop.")
    if word == "help":
        return Classified(ReplyLabel.QUESTION, 1.0, LabelSource.KEYWORD, "Texted HELP.")
    return None


def store_reply(
    db: Session,
    agency_id: uuid.UUID,
    *,
    channel: Channel,
    thread: OutreachThread,
    body: str,
    from_address: str,
    to_address: str,
    provider_id: str | None,
    job_id: uuid.UUID | None,
    subject: str | None = None,
) -> OutreachMessage:
    now = _now()
    message = OutreachMessage(
        id=uuid.uuid4(),
        thread=thread,
        candidate_id=thread.candidate_id,
        job_id=job_id,
        channel=channel,
        direction=Direction.INBOUND,
        kind=MessageKind.INBOUND,
        status=MessageStatus.RECEIVED,
        subject=subject,
        body=body,
        to_address=to_address,
        from_address=from_address,
        provider_message_id=provider_id,
    )
    db.add(message)
    thread.last_message_at = thread.last_inbound_at = now
    thread.unread_count += 1
    thread.needs_reply = True
    log_activity(
        db,
        actor=Actor.system(),
        action="outreach_message.received",
        entity_type="outreach_message",
        entity_id=message.id,
        metadata={"channel": channel, "job_id": job_id, "candidate_id": thread.candidate_id},
    )
    db.flush()
    if thread.candidate_id is not None:
        from app.modules.nudges.actions import candidate_replied  # nudges send through outreach

        try:
            with db.begin_nested():
                candidate_replied(db, thread.candidate_id, now)
        except Exception:  # the reply, and a STOP in it, must be stored whatever happens here
            logger.exception("ending the nudges of candidate %s failed", thread.candidate_id)
    label = _keyword_label(db, channel, thread.address, body)
    if label is not None:
        apply_label(db, message, label, actor=Actor.system())
    else:
        enqueue_classify(db, agency_id, message.id)
    return message


def receive_sms(sms: InboundSms, *, agency_id: uuid.UUID | None = None) -> Outcome:
    if not sms.from_number:
        return Outcome.IGNORED
    if agency_id is None:
        found = cross_tenant_lookup("lookup_sms_number", sms.to_number) if sms.to_number else None
        if found is None:
            logger.info("inbound text to an unknown number; ignored")
            return Outcome.IGNORED
        agency_id = found.agency_id
    with tenant_session(agency_id) as db:
        exists = db.scalar(
            select(OutreachMessage.id).where(OutreachMessage.provider_message_id == sms.message_sid)
        )
        if exists is not None:
            return Outcome.DUPLICATE
        agency = db.get(Agency, agency_id)
        thread = db.scalar(
            select(OutreachThread).where(
                OutreachThread.channel == Channel.SMS, OutreachThread.address == sms.from_number
            )
        )
        if thread is None or thread.candidate_id is None:
            candidate = _candidate_for(db, Channel.SMS, sms.from_number)
            thread = thread_for(
                db, Channel.SMS, sms.from_number, candidate.id if candidate else None
            )
        body = sms.body.strip() or ("[picture]" if sms.media_count else "")
        try:
            db.flush()
            store_reply(
                db,
                agency_id,
                channel=Channel.SMS,
                thread=thread,
                body=body,
                from_address=sms.from_number,
                to_address=sms.to_number or (agency.sms_from_number if agency else "") or "",
                provider_id=sms.message_sid,
                job_id=last_job(db, thread.id, _now()),
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if _duplicate(exc):
                return Outcome.DUPLICATE
            raise
    return Outcome.STORED


_STATUS = {
    "delivered": MessageStatus.DELIVERED,
    "undelivered": MessageStatus.FAILED,
    "failed": MessageStatus.FAILED,
}


def receive_sms_status(update: SmsStatusUpdate) -> Outcome:
    status = _STATUS.get(update.status)
    if status is None or not update.from_number:
        return Outcome.IGNORED
    found = cross_tenant_lookup("lookup_sms_number", update.from_number)
    if found is None:
        return Outcome.IGNORED
    with tenant_session(found.agency_id) as db:
        message = db.scalar(
            select(OutreachMessage)
            .where(OutreachMessage.provider_message_id == update.message_sid)
            .with_for_update()
        )
        if message is None or message.status in (MessageStatus.DELIVERED, MessageStatus.FAILED):
            return Outcome.IGNORED
        message.status = status
        if status is MessageStatus.DELIVERED:
            message.delivered_at = _now()
        else:
            message.error = f"The carrier didn't deliver it (error {update.error_code})."
        log_activity(
            db,
            actor=Actor.system(),
            action=f"outreach_message.{status.value}",
            entity_type="outreach_message",
            entity_id=message.id,
            metadata={
                "channel": message.channel,
                "job_id": message.job_id,
                "error_code": update.error_code,
            },
        )
        if update.error_code == 21610:
            compliance.suppress(
                db,
                channel=Channel.SMS,
                address=message.to_address,
                reason=SuppressionReason.CARRIER,
                actor=Actor.system(),
                message_id=message.id,
            )
        db.commit()
    return Outcome.UPDATED


def email_token(recipients: list[str], prefix: str) -> str | None:
    domain = re.escape(get_settings().inbound_email_domain.lower())
    pattern = re.compile(rf"^{prefix}\+{_TOKEN}@{domain}$")
    for recipient in recipients:
        match = pattern.match(recipient.strip().lower())
        if match:
            return match.group(1)
    return None


def is_outreach_email(email: InboundEmail) -> bool:
    return any(email_token(email.recipients, p) for p in ("reply", "unsubscribe"))


def strip_quoted(text: str) -> str:
    """The new part of an email reply, without the quoted message below it."""
    kept = []
    for line in text.splitlines():
        if _QUOTE_START.match(line.strip()) or line.lstrip().startswith(">"):
            break
        kept.append(line)
    return "\n".join(kept).strip() or text.strip()


def receive_email(email: InboundEmail) -> Outcome:
    token = email_token(email.recipients, "unsubscribe")
    if token is not None:
        return unsubscribe(token)
    token = email_token(email.recipients, "reply")
    found = cross_tenant_lookup("lookup_reply_address", token) if token else None
    if found is None:
        return Outcome.IGNORED
    with tenant_session(found.agency_id) as db:
        if email.message_id and db.scalar(
            select(OutreachMessage.id).where(
                OutreachMessage.provider_message_id == email.message_id
            )
        ):
            return Outcome.DUPLICATE
        original = db.get(OutreachMessage, found.message_id)
        if original is None:
            return Outcome.IGNORED
        thread = db.get(OutreachThread, original.thread_id)
        assert thread is not None
        try:
            store_reply(
                db,
                found.agency_id,
                channel=Channel.EMAIL,
                thread=thread,
                body=strip_quoted(email.text)[:10_000],
                from_address=email.from_email or thread.address,
                to_address=email.recipients[0] if email.recipients else "",
                provider_id=email.message_id,
                job_id=original.job_id,
                subject=email.subject,
            )
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if _duplicate(exc):
                return Outcome.DUPLICATE
            raise
    return Outcome.STORED


def _thread_by_token(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    found = (
        cross_tenant_lookup("lookup_outreach_link", token) if re.fullmatch(_TOKEN, token) else None
    )
    if found is None:
        raise NotFoundError("This link isn't valid.")
    return found.agency_id, found.thread_id


def unsubscribe_status(token: str) -> tuple[str, str, bool]:
    """(agency name, masked address, already unsubscribed) for the unsubscribe page."""
    agency_id, thread_id = _thread_by_token(token)
    with tenant_session(agency_id) as db:
        thread, agency = db.get(OutreachThread, thread_id), db.get(Agency, agency_id)
        if thread is None or agency is None or thread.channel is not Channel.EMAIL:
            raise NotFoundError("This link isn't valid.")
        name, _, domain = thread.address.partition("@")
        masked = f"{name[:2]}…@{domain}"
        blocked = compliance.active_suppression(db, Channel.EMAIL, thread.address) is not None
        return agency.name, masked, blocked


def unsubscribe(token: str) -> Outcome:
    try:
        agency_id, thread_id = _thread_by_token(token)
    except NotFoundError:
        return Outcome.IGNORED
    with tenant_session(agency_id) as db:
        thread = db.get(OutreachThread, thread_id)
        if thread is None or thread.channel is not Channel.EMAIL:
            return Outcome.IGNORED
        compliance.suppress(
            db,
            channel=Channel.EMAIL,
            address=thread.address,
            reason=SuppressionReason.UNSUBSCRIBE,
            actor=Actor.system(),
        )
        db.commit()
    return Outcome.UNSUBSCRIBED


def classify_stored(agency_id: uuid.UUID, message_id: uuid.UUID) -> None:
    """Celery task body: label a reply that wasn't a keyword."""
    from app.modules.outreach.classify import classify

    with tenant_session(agency_id) as db:
        message = db.get(OutreachMessage, message_id)
        if message is None or message.label is not None:
            return
        body = message.body
        ours = db.scalar(
            select(OutreachMessage.body)
            .where(
                OutreachMessage.thread_id == message.thread_id,
                OutreachMessage.direction == Direction.OUTBOUND,
                OutreachMessage.created_at < message.created_at,
            )
            .order_by(OutreachMessage.created_at.desc())
            .limit(1)
        )
    result = classify(body, ours)
    with tenant_session(agency_id) as db:
        message = db.scalar(
            select(OutreachMessage).where(OutreachMessage.id == message_id).with_for_update()
        )
        if message is None or message.label is not None:
            return
        apply_label(
            db,
            message,
            result,
            actor=Actor.ai() if result.source is LabelSource.AI else Actor.system(),
        )
        db.commit()


def relabel(db: Session, message: OutreachMessage, label: ReplyLabel, user_id: uuid.UUID) -> None:
    """A recruiter corrects a label. A STOP keyword can only be undone by the candidate."""
    if message.direction is not Direction.INBOUND:
        raise DomainError("Only replies have labels.")
    if message.label is ReplyLabel.OPT_OUT and message.label_source is LabelSource.KEYWORD:
        raise DomainError("The candidate texted STOP; only they can opt back in, by texting START.")
    if label is ReplyLabel.OPT_IN:
        raise DomainError("Only the candidate can opt back in, by texting START.")
    # Only blocks this message's reading caused, and only readings that can be wrong. A STOP
    # or unsubscribe that came later took the row over (compliance.suppress).
    rows = db.scalars(
        select(ContactSuppression).where(
            ContactSuppression.message_id == message.id,
            ContactSuppression.lifted_at.is_(None),
            ContactSuppression.reason.in_(compliance.CORRECTABLE),
        )
    )
    if label not in (ReplyLabel.OPT_OUT, ReplyLabel.WRONG_NUMBER):
        for row in list(rows):
            compliance.lift(
                db,
                channel=row.channel,
                address=row.address,
                actor=Actor.user(user_id),
                by_candidate=False,
            )
    apply_label(
        db,
        message,
        Classified(label, 1.0, LabelSource.RECRUITER, "Set by a recruiter."),
        actor=Actor.user(user_id),
    )
