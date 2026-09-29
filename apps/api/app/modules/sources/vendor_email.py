"""Reading one vendor email (RFC 822 bytes) for the email inbox adapter: headers, body text,
attachments, and whether it is an automatic message to skip. No I/O here."""

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import parseaddr, parsedate_to_datetime

from app.modules.integrations.inbound_email import InboundAttachment, InboundEmail, html_to_text

MAX_ATTACHMENTS = 10

_AUTO_SUBJECT = re.compile(
    r"^\s*(automatic reply|auto(matic)?[- ]?reply|out of (the )?office|undeliverable|"
    r"delivery status notification|mail delivery (failed|subsystem)|returned mail|"
    r"accepted:|declined:|tentative:|read:)",
    re.IGNORECASE,
)
_SYSTEM_SENDER = re.compile(r"^(mailer-daemon|postmaster|no-?reply-?bounce)@", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class VendorEmail:
    message_id: str
    from_email: str | None
    from_name: str | None
    subject: str | None
    sent_at: datetime | None
    text: str
    html: str | None
    attachments: list[InboundAttachment]
    # Why the message isn't a requirement to store (None when it may be one).
    skip_reason: str | None

    def as_inbound(self) -> InboundEmail:
        """The C2 intake shape, to reuse its attachment reading."""
        return InboundEmail(
            message_id=self.message_id,
            from_email=self.from_email,
            from_name=self.from_name,
            recipients=[],
            subject=self.subject,
            text=self.text,
            sent_at=self.sent_at,
            spf=None,
            dkim=None,
            attachments=self.attachments,
        )


def _header(message: EmailMessage, name: str) -> str:
    try:
        return str(message.get(name, "") or "").strip()
    except (ValueError, TypeError):  # a malformed header the policy can't parse
        return ""


def _sent_at(message: EmailMessage) -> datetime | None:
    value = _header(message, "Date")
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _part_text(message: EmailMessage, subtype: str) -> str | None:
    part = message.get_body(preferencelist=(subtype,))
    if part is None:
        return None
    try:
        content = part.get_content()
    except (LookupError, ValueError):  # an unknown charset
        payload = part.get_payload(decode=True) or b""
        content = payload.decode("utf-8", errors="replace")
    return content if isinstance(content, str) else None


def _attachments(message: EmailMessage) -> list[InboundAttachment]:
    found = []
    for part in message.iter_attachments():
        if len(found) >= MAX_ATTACHMENTS:
            break
        data = part.get_payload(decode=True)
        if isinstance(data, bytes) and data:
            found.append(
                InboundAttachment(
                    part.get_filename() or "attachment", part.get_content_type(), data
                )
            )
    return found


def _skip_reason(
    message: EmailMessage, subject: str, from_email: str | None, own: str
) -> str | None:
    auto = _header(message, "Auto-Submitted").lower()
    if (
        (auto and auto != "no")
        or _header(message, "X-Autoreply")
        or _header(message, "X-Autorespond")
    ):
        return "auto_reply"
    if _header(message, "Precedence").lower() == "auto_reply":
        return "auto_reply"
    if message.get_content_type() == "multipart/report" or (
        from_email and _SYSTEM_SENDER.match(from_email)
    ):
        return "bounce"
    if _AUTO_SUBJECT.match(subject):
        return "auto_reply"
    if from_email and own and from_email == own.lower():
        return "own_message"  # the agency's own mail, e.g. a reply saved to the folder
    return None


_SUBJECT_PREFIX = re.compile(r"^\s*((re|fw|fwd)\s*:\s*|\[[^\]]{1,40}\]\s*)+", re.IGNORECASE)
_SUBJECT_LEAD = re.compile(
    r"^\s*((urgent|immediate|hot|new|direct client|dc)\s+)*"
    r"(requirement|req|need|position|opening|job|role)s?\s*[:|\-–]\s*",
    re.IGNORECASE,
)


def subject_title(subject: str | None) -> str | None:
    """A title from the subject line for an email without a title label:
    "RE: Urgent Requirement: Java Developer - Dallas" becomes "Java Developer - Dallas"."""
    if not subject:
        return None
    title = _SUBJECT_LEAD.sub("", _SUBJECT_PREFIX.sub("", subject)).strip(" -|:")
    return title[:300] or None


def read_email(raw: bytes, *, own_address: str = "") -> VendorEmail:
    message = message_from_bytes(raw, policy=policy.default)
    assert isinstance(message, EmailMessage)
    from_name, from_email = parseaddr(_header(message, "From"))
    from_email = from_email.lower() or None
    subject = re.sub(r"\s+", " ", _header(message, "Subject"))[:500]
    message_id = _header(message, "Message-ID")[:300]
    if not message_id:
        # A digest still recognises the same message on the next run.
        digest = hashlib.sha256(raw).hexdigest()
        message_id = f"<sha256:{digest}>"
    html = _part_text(message, "html")
    text = _part_text(message, "plain") or ""
    if not text.strip() and html:
        text = html_to_text(html)
    reason = _skip_reason(message, subject, from_email, own_address)
    if reason is None and not text.strip():
        reason = "empty"
    return VendorEmail(
        message_id=message_id,
        from_email=from_email,
        from_name=(from_name or "").strip()[:200] or None,
        subject=subject or None,
        sent_at=_sent_at(message),
        text=text,
        html=html,
        attachments=_attachments(message),
        skip_reason=reason,
    )
