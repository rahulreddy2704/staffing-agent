"""Inbound SMS adapter (Twilio webhooks). Turns Twilio's form posts into InboundSms and
SmsStatusUpdate; nothing else in the app knows Twilio's field names.

- Incoming texts: `MessageSid`, `From`, `To`, `Body`, `NumMedia` (pictures aren't stored).
- Status callbacks: `MessageSid`, `MessageStatus` (queued, sent, delivered, undelivered,
  failed...), `ErrorCode`, and the `From` number the text was sent from.
- Every request carries `X-Twilio-Signature`: base64 HMAC-SHA1, keyed with the auth token, of
  the full URL Twilio called followed by each POST parameter's name and value, sorted by name.
"""

import base64
import hashlib
import hmac
from dataclasses import dataclass

from app.modules.candidates.normalize import normalize_phone

MAX_BODY = 2_000


@dataclass(frozen=True, slots=True)
class InboundSms:
    message_sid: str
    from_number: str | None
    to_number: str | None
    body: str
    media_count: int


@dataclass(frozen=True, slots=True)
class SmsStatusUpdate:
    message_sid: str
    status: str
    error_code: int | None
    # The agency's number the text was sent from, which identifies the agency.
    from_number: str | None


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def parse_inbound(fields: dict[str, str]) -> InboundSms | None:
    """None when the post isn't an incoming text (no message id)."""
    sid = (fields.get("MessageSid") or fields.get("SmsSid") or "").strip()
    if not sid:
        return None
    return InboundSms(
        message_sid=sid[:64],
        from_number=normalize_phone(fields.get("From")),
        to_number=normalize_phone(fields.get("To")),
        body=(fields.get("Body") or "")[:MAX_BODY],
        media_count=_int(fields.get("NumMedia")) or 0,
    )


def parse_status(fields: dict[str, str]) -> SmsStatusUpdate | None:
    sid = (fields.get("MessageSid") or fields.get("SmsSid") or "").strip()
    status = (fields.get("MessageStatus") or fields.get("SmsStatus") or "").strip().lower()
    if not sid or not status:
        return None
    return SmsStatusUpdate(
        message_sid=sid[:64],
        status=status[:20],
        error_code=_int(fields.get("ErrorCode")),
        from_number=normalize_phone(fields.get("From")),
    )


def signature(url: str, params: list[tuple[str, str]], auth_token: str) -> str:
    payload = url + "".join(name + value for name, value in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def valid_signature(
    url: str, params: list[tuple[str, str]], provided: str | None, auth_token: str
) -> bool:
    if not provided:
        return False
    return hmac.compare_digest(signature(url, params, auth_token), provided.strip())
