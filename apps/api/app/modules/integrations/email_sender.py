"""Outbound email adapter. The rest of the app sends email only through get_email_sender().

`console` (the default) writes emails to the log; `sendgrid` sends them. Outreach (C4) adds a
sender name, a reply-to address and List-Unsubscribe headers per message.
"""

import base64
import logging
import uuid
from dataclasses import dataclass, field
from email.utils import parseaddr
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailAttachment:
    filename: str
    # The full Content-Type, e.g. "text/calendar; method=REQUEST; charset=UTF-8".
    content_type: str
    data: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str | None = None
    # Overrides EMAIL_FROM (outreach sends from OUTREACH_EMAIL_FROM under the recruiter's name).
    from_address: str | None = None
    reply_to: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    attachments: tuple[EmailAttachment, ...] = ()


class EmailDeliveryError(Exception):
    """Temporary failure (network, rate limit, provider outage). Safe to retry."""


class EmailUncertainError(EmailDeliveryError):
    """The request may have reached SendGrid (timeout after sending, 5xx). Invites retry
    it; outreach doesn't, so a candidate never gets the same email twice."""


class EmailRejectedError(Exception):
    """The provider refused the message (bad address, bad credentials). Don't retry."""


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> str | None:
        """Send and return the provider's message id, when it gives one."""
        ...


class ConsoleEmailSender:
    """Development sender: logs the email instead of sending it."""

    def send(self, message: EmailMessage) -> str | None:
        logger.info(
            "email (console backend)\nTo: %s\nSubject: %s\n\n%s",
            message.to,
            message.subject,
            message.text,
        )
        return f"console-{uuid.uuid4().hex}"


class SendGridEmailSender:
    API_URL = "https://api.sendgrid.com/v3/mail/send"

    def __init__(
        self, api_key: str, from_address: str, *, client: httpx.Client | None = None
    ) -> None:
        self._api_key = api_key
        self._from_name, self._from_email = parseaddr(from_address)
        self._client = client

    def send(self, message: EmailMessage) -> str | None:
        if self._client is not None:
            return self._send(self._client, message)
        with httpx.Client(timeout=10.0) as client:
            return self._send(client, message)

    def _send(self, client: httpx.Client, message: EmailMessage) -> str | None:
        from_name, from_email = self._from_name, self._from_email
        if message.from_address:
            from_name, from_email = parseaddr(message.from_address)
        sender: dict[str, str] = {"email": from_email}
        if from_name:
            sender["name"] = from_name
        content = [{"type": "text/plain", "value": message.text}]
        if message.html:
            content.append({"type": "text/html", "value": message.html})
        payload = {
            "personalizations": [{"to": [{"email": message.to}]}],
            "from": sender,
            "subject": message.subject,
            "content": content,
            # Links carry one-time tokens; don't route them through SendGrid's click redirector.
            "tracking_settings": {"click_tracking": {"enable": False, "enable_text": False}},
        }
        if message.reply_to:
            payload["reply_to"] = {"email": message.reply_to}
        if message.headers:
            payload["headers"] = dict(message.headers)
        if message.attachments:
            payload["attachments"] = [
                {
                    "content": base64.b64encode(item.data).decode(),
                    "type": item.content_type,
                    "filename": item.filename,
                    "disposition": "attachment",
                }
                for item in message.attachments
            ]
        try:
            response = client.post(
                self.API_URL, json=payload, headers={"Authorization": f"Bearer {self._api_key}"}
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise EmailDeliveryError(f"Couldn't reach SendGrid: {type(exc).__name__}") from exc
        except httpx.HTTPError as exc:
            raise EmailUncertainError(
                f"SendGrid didn't answer ({type(exc).__name__}); the email may have gone out"
            ) from exc
        if response.status_code == 429:
            raise EmailDeliveryError("SendGrid rate limited the email")
        if response.status_code >= 500:
            raise EmailUncertainError(
                f"SendGrid returned {response.status_code}; the email may have gone out"
            )
        if response.status_code >= 400:
            raise EmailRejectedError(
                f"SendGrid rejected the email ({response.status_code}): {response.text[:500]}"
            )
        return response.headers.get("X-Message-Id")


def get_email_sender() -> EmailSender:
    settings = get_settings()
    if settings.email_backend == "sendgrid":
        if settings.sendgrid_api_key is None:
            raise RuntimeError("EMAIL_BACKEND=sendgrid requires SENDGRID_API_KEY")
        return SendGridEmailSender(
            settings.sendgrid_api_key.get_secret_value(), settings.email_from
        )
    return ConsoleEmailSender()
