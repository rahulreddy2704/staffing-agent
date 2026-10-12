"""Who may be contacted, on which channel, and when (TCPA, CTIA and CAN-SPAM).

Every send path goes through check(): when a message is queued and again right before it is
sent, so a STOP that arrives in between still wins.

- SMS needs the candidate's consent (sms_opt_in) and a US number. A reply to someone who
  texted in the last 24 hours needs no prior consent (they started the conversation).
- Suppressions block an address on a channel for the whole agency, whichever candidate record
  it's on, so a re-import or a duplicate can't bring a number back.
- Quiet hours (SMS): texts go out between the agency's start and end hour in the candidate's
  time zone, from their state. A state that spans zones, or an unknown one, must be inside
  the window in every zone it could be in.
- Limits: at most N messages we start per candidate per day and per week. Replies are exempt,
  and so are service notices (a booked interview's confirmation and reminders), which still
  need consent and wait out quiet hours.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate, CandidateStatus, ConsentSource
from app.modules.outreach.agency_settings import OutreachSettings
from app.modules.outreach.models import (
    BlockReason,
    Channel,
    ContactSuppression,
    Direction,
    MessageKind,
    MessageStatus,
    OutreachMessage,
    SuppressionReason,
)

REPLY_WINDOW = timedelta(hours=24)
US_NUMBER = re.compile(r"\+1\d{10}")
PENDING = (MessageStatus.SCHEDULED, MessageStatus.QUEUED)
STARTED = (*PENDING, MessageStatus.SENDING, MessageStatus.SENT, MessageStatus.DELIVERED)

# The FCC's revocation words (a reply that is just one of these revokes consent), plus the
# common carrier keywords. START / UNSTOP opt back in; YES does too when the number is blocked.
STOP_WORDS = frozenset(
    {"stop", "stopall", "stop all", "unsubscribe", "cancel", "end", "quit", "opt out",
     "optout", "opt-out", "revoke", "remove me", "stop texting", "stop texting me"}
)  # fmt: skip
START_WORDS = frozenset({"start", "unstop"})
# Opt-outs read from a reply's words (the AI or phrase rules), which a recruiter may correct.
CORRECTABLE = frozenset({SuppressionReason.OPT_OUT_REPLY, SuppressionReason.WRONG_NUMBER})
HELP_WORDS = frozenset({"help", "info"})

_EASTERN, _CENTRAL = "America/New_York", "America/Chicago"
_MOUNTAIN, _PACIFIC = "America/Denver", "America/Los_Angeles"
CONTINENTAL = (_EASTERN, _CENTRAL, _MOUNTAIN, _PACIFIC)
_E, _C, _M, _P = (_EASTERN,), (_CENTRAL,), (_MOUNTAIN,), (_PACIFIC,)
STATE_ZONES: dict[str, tuple[str, ...]] = {
    "AL": _C, "AK": ("America/Anchorage",), "AZ": ("America/Phoenix",), "AR": _C, "CA": _P,
    "CO": _M, "CT": _E, "DE": _E, "DC": _E, "FL": (_EASTERN, _CENTRAL), "GA": _E,
    "HI": ("Pacific/Honolulu",), "ID": (_MOUNTAIN, _PACIFIC), "IL": _C,
    "IN": (_EASTERN, _CENTRAL), "IA": _C, "KS": (_CENTRAL, _MOUNTAIN),
    "KY": (_EASTERN, _CENTRAL), "LA": _C, "ME": _E, "MD": _E, "MA": _E,
    "MI": (_EASTERN, _CENTRAL), "MN": _C, "MS": _C, "MO": _C, "MT": _M,
    "NE": (_CENTRAL, _MOUNTAIN), "NV": _P, "NH": _E, "NJ": _E, "NM": _M, "NY": _E, "NC": _E,
    "ND": (_CENTRAL, _MOUNTAIN), "OH": _E, "OK": _C, "OR": (_PACIFIC, _MOUNTAIN), "PA": _E,
    "RI": _E, "SC": _E, "SD": (_CENTRAL, _MOUNTAIN), "TN": (_CENTRAL, _EASTERN),
    "TX": (_CENTRAL, _MOUNTAIN), "UT": _M, "VT": _E, "VA": _E, "WA": _P, "WV": _E, "WI": _C,
    "WY": _M, "PR": ("America/Puerto_Rico",),
}  # fmt: skip


def _now() -> datetime:
    return datetime.now(UTC)


def keyword(body: str) -> str | None:
    """ "stop", "start" or "help" when the whole message is that keyword."""
    text = re.sub(r"[^a-z -]", "", body.strip().lower()).strip()
    text = re.sub(r"\s+", " ", text)
    if text in STOP_WORDS:
        return "stop"
    if text in START_WORDS:
        return "start"
    if text in HELP_WORDS:
        return "help"
    return None


# Area codes outside the continental zones, for candidates with no state on file.
_PUERTO_RICO = ("America/Puerto_Rico",)  # Atlantic time all year, no daylight saving
AREA_ZONES = {
    "808": ("Pacific/Honolulu",),
    "907": ("America/Anchorage",),
    "787": _PUERTO_RICO,
    "939": _PUERTO_RICO,
    "340": _PUERTO_RICO,  # US Virgin Islands
    "671": ("Pacific/Guam",),
    "670": ("Pacific/Saipan",),
    "684": ("Pacific/Pago_Pago",),
}


def zones_for(state: str | None, number: str | None = None) -> tuple[str, ...]:
    """The time zones the candidate could be in: from their state, else from a Hawaii or
    Alaska area code, else any continental zone."""
    zones = STATE_ZONES.get((state or "").strip().upper())
    if zones is not None:
        return zones
    area = number[2:5] if number and number.startswith("+1") else ""
    return AREA_ZONES.get(area, CONTINENTAL)


def _allowed(moment: datetime, zones: tuple[str, ...], start: int, end: int) -> bool:
    for zone in zones:
        local = moment.astimezone(ZoneInfo(zone))
        if not start <= local.hour + local.minute / 60 < end:
            return False
    return True


def next_allowed(
    now: datetime, zones: tuple[str, ...], start_hour: int, end_hour: int
) -> datetime | None:
    """None when a text may go out now; otherwise the first quarter hour when it may."""
    if _allowed(now, zones, start_hour, end_hour):
        return None
    moment = now.replace(second=0, microsecond=0) + timedelta(minutes=15 - now.minute % 15)
    for _ in range(4 * 72):
        if _allowed(moment, zones, start_hour, end_hour):
            return moment
        moment += timedelta(minutes=15)
    raise ValueError("the quiet hours leave no time to send")


def active_suppression(db: Session, channel: Channel, address: str) -> ContactSuppression | None:
    return db.scalar(
        select(ContactSuppression).where(
            ContactSuppression.channel == channel,
            ContactSuppression.address == address,
            ContactSuppression.lifted_at.is_(None),
        )
    )


def started_since(db: Session, candidate_id: uuid.UUID, since: datetime) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(OutreachMessage)
            .where(
                OutreachMessage.candidate_id == candidate_id,
                OutreachMessage.kind == MessageKind.OUTREACH,
                OutreachMessage.status.in_(STARTED),
                OutreachMessage.created_at > since,
            )
        )
        or 0
    )


def recently_wrote(db: Session, thread_id: uuid.UUID | None, now: datetime) -> bool:
    if thread_id is None:
        return False
    last = db.scalar(
        select(func.max(OutreachMessage.created_at)).where(
            OutreachMessage.thread_id == thread_id,
            OutreachMessage.direction == Direction.INBOUND,
        )
    )
    return last is not None and last > now - REPLY_WINDOW


@dataclass(frozen=True, slots=True)
class Verdict:
    block: BlockReason | None = None
    # SMS only: quiet hours; the message waits until then.
    send_after: datetime | None = None


def check(
    db: Session,
    *,
    agency: Agency,
    settings: OutreachSettings,
    channel: Channel,
    address: str | None,
    candidate: Candidate | None,
    kind: MessageKind,
    now: datetime | None = None,
    exclude_message: uuid.UUID | None = None,
) -> Verdict:
    now = now or _now()
    if not address:
        return Verdict(BlockReason.NO_ADDRESS)
    if candidate is not None and candidate.status is CandidateStatus.DO_NOT_USE:
        return Verdict(BlockReason.DO_NOT_USE)
    if active_suppression(db, channel, address) is not None:
        return Verdict(BlockReason.OPTED_OUT)
    if channel is Channel.SMS:
        if not US_NUMBER.fullmatch(address):
            return Verdict(BlockReason.INVALID_ADDRESS)
        if not agency.sms_from_number:
            return Verdict(BlockReason.NO_SMS_NUMBER)
        if kind in (MessageKind.OUTREACH, MessageKind.SERVICE) and not (
            candidate and candidate.sms_opt_in
        ):
            return Verdict(BlockReason.NO_CONSENT)
    else:
        if candidate is not None and candidate.email_opt_out:
            return Verdict(BlockReason.OPTED_OUT)
        if not settings.postal_address:
            return Verdict(BlockReason.NO_POSTAL_ADDRESS)
    if kind is MessageKind.REPLY:
        return Verdict()
    if candidate is not None and kind is not MessageKind.SERVICE:
        day = started_since(db, candidate.id, now - timedelta(days=1))
        week = started_since(db, candidate.id, now - timedelta(days=7))
        if exclude_message is not None:  # the message being checked is already counted
            day, week = day - 1, week - 1
        if day >= settings.daily_limit or week >= settings.weekly_limit:
            return Verdict(BlockReason.LIMIT_REACHED)
    if channel is Channel.SMS:
        zones = zones_for(candidate.state if candidate else None, address)
        start, end = settings.quiet_start_hour, settings.quiet_end_hour
        return Verdict(send_after=next_allowed(now, zones, start, end))
    return Verdict()


def _candidates_with(channel: Channel, address: str):  # noqa: ANN202
    column = Candidate.phones if channel is Channel.SMS else Candidate.emails
    return column.contains([address])


def _consenting(channel: Channel):  # noqa: ANN202
    if channel is Channel.SMS:
        return Candidate.sms_opt_in.is_(True)
    return Candidate.email_opt_out.is_(False)


def suppress(
    db: Session,
    *,
    channel: Channel,
    address: str,
    reason: SuppressionReason,
    actor: Actor,
    message_id: uuid.UUID | None = None,
) -> ContactSuppression | None:
    """Block `address` on `channel`: clear consent on every candidate with it and cancel texts
    or emails still waiting to go out. None if it was already blocked.

    When the existing block came from a reading that can be wrong (the AI or phrase rules) and
    this one can't (STOP, unsubscribe, the carrier), this one takes the row over, so a
    recruiter correcting the earlier reading can't lift it."""
    row = active_suppression(db, channel, address)
    if row is not None:
        if row.reason in CORRECTABLE and reason not in CORRECTABLE:
            replaced = row.reason
            row.reason, row.message_id = reason, message_id
            log_activity(
                db,
                actor=actor,
                action="contact.opted_out",
                entity_type="contact_suppression",
                entity_id=row.id,
                metadata={
                    "channel": channel,
                    "reason": reason,
                    "message_id": message_id,
                    "replaces": replaced,
                },
            )
        return None
    cleared = list(
        db.scalars(
            select(Candidate.id).where(_candidates_with(channel, address), _consenting(channel))
        )
    )
    row = ContactSuppression(
        id=uuid.uuid4(),
        channel=channel,
        address=address,
        reason=reason,
        message_id=message_id,
        cleared_candidate_ids=cleared,
    )
    db.add(row)
    consent = {"sms_opt_in": False} if channel is Channel.SMS else {"email_opt_out": True}
    db.execute(update(Candidate).where(_candidates_with(channel, address)).values(**consent))
    db.execute(
        update(OutreachMessage)
        .where(
            OutreachMessage.channel == channel,
            OutreachMessage.to_address == address,
            OutreachMessage.status.in_(PENDING),
        )
        .values(status=MessageStatus.BLOCKED, block_reason=BlockReason.OPTED_OUT)
    )
    log_activity(
        db,
        actor=actor,
        action="contact.opted_out",
        entity_type="contact_suppression",
        entity_id=row.id,
        metadata={"channel": channel, "reason": reason, "message_id": message_id},
    )
    return row


def lift(db: Session, *, channel: Channel, address: str, actor: Actor, by_candidate: bool) -> bool:
    """Lift the block on `address`.

    - `by_candidate` (they texted START): they opted in, so every record with the address
      gets consent.
    - Otherwise (a recruiter correcting the AI's reading of a reply): only the consent this
      block took away comes back, never consent the candidate didn't give."""
    row = active_suppression(db, channel, address)
    if row is None:
        return False
    row.lifted_at = _now()
    consent: dict[str, object] = (
        {"sms_opt_in": True} if channel is Channel.SMS else {"email_opt_out": False}
    )
    if by_candidate:
        who = _candidates_with(channel, address)
        if channel is Channel.SMS:
            # The evidence for the consent they just gave (a recruiter's correction keeps the
            # evidence of the consent it restores).
            consent |= {
                "sms_consent_source": ConsentSource.INBOUND_TEXT,
                "sms_consent_at": row.lifted_at,
                "sms_consent_by_user_id": None,
            }
    else:
        who = Candidate.id.in_(row.cleared_candidate_ids or [])
    db.execute(update(Candidate).where(who).values(**consent))
    log_activity(
        db,
        actor=actor,
        action="contact.opted_in",
        entity_type="contact_suppression",
        entity_id=row.id,
        metadata={"channel": channel, "by_candidate": by_candidate},
    )
    return True
