"""What goes on the wire for one outgoing message: the SMS or email payload, built from the
message's channel, sender and reply address. No database and no sending (see delivery.py)."""

from dataclasses import dataclass
from email.utils import formataddr, make_msgid

from app.core.config import get_settings
from app.modules.integrations import smtp_sender
from app.modules.integrations.email_sender import EmailMessage
from app.modules.integrations.sms_sender import SmsMessage
from app.modules.outreach import rendering
from app.modules.outreach.models import Channel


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


def from_address(payload: Payload) -> str | None:
    if isinstance(payload, SmsMessage):
        return payload.sender
    if isinstance(payload, MailboxEmail):
        return formataddr((payload.email.from_name or "", payload.email.from_email))
    return payload.from_address
