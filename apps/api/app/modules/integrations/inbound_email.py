"""Inbound email adapter (SendGrid Inbound Parse). Turns the webhook's multipart form into an
InboundEmail; nothing else in the app knows SendGrid's field names.

SendGrid posts every message sent to the inbound domain as multipart/form-data: `from`, `to`,
`subject`, `text`, `html`, `headers` (the raw header block, where Message-ID and Date live),
`envelope` (JSON with the SMTP recipients), `SPF`, `dkim`, and files `attachment1..N`
described by `attachment-info`. Messages are at most 30 MB.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.parser import HeaderParser
from email.utils import getaddresses, parseaddr, parsedate_to_datetime
from html.parser import HTMLParser

MAX_ATTACHMENTS = 10


@dataclass(frozen=True, slots=True)
class InboundAttachment:
    filename: str
    content_type: str
    data: bytes


@dataclass(frozen=True, slots=True)
class InboundEmail:
    message_id: str | None
    from_email: str | None
    from_name: str | None
    # Envelope recipients first (the address SendGrid delivered to), then the To header.
    recipients: list[str]
    subject: str | None
    text: str
    sent_at: datetime | None
    spf: str | None
    dkim: str | None
    attachments: list[InboundAttachment] = field(default_factory=list)
    # The text fields as received, kept with the job for reference.
    raw_fields: dict[str, str] = field(default_factory=dict)


class _TextExtractor(HTMLParser):
    """HTML body to plain text, for emails without a text part."""

    _BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: object) -> None:
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head"):
            self._skip = max(0, self._skip - 1)
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html)
    text = "".join(extractor.parts)
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


def _address_list(value: str | None) -> list[str]:
    return [address.lower() for _, address in getaddresses([value or ""]) if "@" in address]


def _envelope_recipients(envelope: str | None) -> list[str]:
    try:
        data = json.loads(envelope or "{}")
    except json.JSONDecodeError:
        return []
    recipients = data.get("to") if isinstance(data, dict) else None
    if isinstance(recipients, str):
        recipients = [recipients]
    return [r.strip().lower() for r in recipients or [] if isinstance(r, str) and "@" in r]


def _sent_at(headers: str | None) -> datetime | None:
    value = HeaderParser().parsestr(headers or "").get("Date")
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _message_id(headers: str | None) -> str | None:
    value = HeaderParser().parsestr(headers or "").get("Message-ID")
    return value.strip()[:300] if value and value.strip() else None


def parse_sendgrid(
    fields: dict[str, str], files: dict[str, tuple[str, str, bytes]]
) -> InboundEmail:
    """`fields` are the form's text fields; `files` maps `attachmentN` to
    (filename, content type, bytes)."""
    from_name, from_email = parseaddr(fields.get("from", ""))
    recipients = _envelope_recipients(fields.get("envelope"))
    recipients += [r for r in _address_list(fields.get("to")) if r not in recipients]
    text = fields.get("text") or ""
    if not text.strip() and fields.get("html"):
        text = html_to_text(fields["html"])
    try:
        info = json.loads(fields.get("attachment-info") or "{}")
    except json.JSONDecodeError:
        info = {}
    attachments = []
    for name in sorted(files, key=lambda n: int(re.sub(r"\D", "", n) or 0))[:MAX_ATTACHMENTS]:
        filename, content_type, data = files[name]
        described = info.get(name) if isinstance(info, dict) else None
        if isinstance(described, dict):
            filename = described.get("filename") or filename
            content_type = described.get("type") or content_type
        attachments.append(InboundAttachment(filename or name, content_type or "", data))
    keep = ("from", "to", "subject", "headers", "envelope", "SPF", "dkim", "text", "html")
    return InboundEmail(
        message_id=_message_id(fields.get("headers")),
        from_email=from_email.lower() or None,
        from_name=from_name or None,
        recipients=recipients,
        subject=(fields.get("subject") or "").strip()[:500] or None,
        text=text,
        sent_at=_sent_at(fields.get("headers")),
        spf=(fields.get("SPF") or "").strip()[:50] or None,
        dkim=(fields.get("dkim") or "").strip()[:300] or None,
        attachments=attachments,
        raw_fields={key: fields[key] for key in keep if key in fields},
    )


def recipient_token(recipients: list[str], domain: str) -> str | None:
    """The agency token from a `jobs+<token>@<domain>` recipient, if any."""
    pattern = re.compile(rf"^jobs\+([0-9a-f]{{32}})@{re.escape(domain.lower())}$")
    for recipient in recipients:
        match = pattern.match(recipient.strip().lower())
        if match:
            return match.group(1)
    return None
