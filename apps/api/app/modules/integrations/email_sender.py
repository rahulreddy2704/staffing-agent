"""Outbound email adapter. The rest of the app sends email only through get_email_sender().

`console` (the default) writes emails to the log; `sendgrid` sends them. Outreach (C4) will
add templates, tracking and opt-out handling on top of this.
"""

import logging
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str | None = None


class EmailDeliveryError(Exception):
    """Temporary failure (network, rate limit, provider outage). Safe to retry."""


class EmailRejectedError(Exception):
    """The provider refused the message (bad address, bad credentials). Don't retry."""


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class ConsoleEmailSender:
    """Development sender: logs the email instead of sending it."""

    def send(self, message: EmailMessage) -> None:
        logger.info(
            "email (console backend)\nTo: %s\nSubject: %s\n\n%s",
            message.to,
            message.subject,
            message.text,
        )


class SendGridEmailSender:
    API_URL = "https://api.sendgrid.com/v3/mail/send"

    def __init__(
        self, api_key: str, from_address: str, *, client: httpx.Client | None = None
    ) -> None:
        self._api_key = api_key
        self._from_name, self._from_email = parseaddr(from_address)
        self._client = client

    def send(self, message: EmailMessage) -> None:
        if self._client is not None:
            self._send(self._client, message)
            return
        with httpx.Client(timeout=10.0) as client:
            self._send(client, message)

    def _send(self, client: httpx.Client, message: EmailMessage) -> None:
        sender: dict[str, str] = {"email": self._from_email}
        if self._from_name:
            sender["name"] = self._from_name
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
        try:
            response = client.post(
                self.API_URL, json=payload, headers={"Authorization": f"Bearer {self._api_key}"}
            )
        except httpx.HTTPError as exc:
            raise EmailDeliveryError(f"SendGrid request failed: {exc}") from exc
        if response.status_code == 429 or response.status_code >= 500:
            raise EmailDeliveryError(f"SendGrid returned {response.status_code}")
        if response.status_code >= 400:
            raise EmailRejectedError(
                f"SendGrid rejected the email ({response.status_code}): {response.text[:500]}"
            )


def get_email_sender() -> EmailSender:
    settings = get_settings()
    if settings.email_backend == "sendgrid":
        if settings.sendgrid_api_key is None:
            raise RuntimeError("EMAIL_BACKEND=sendgrid requires SENDGRID_API_KEY")
        return SendGridEmailSender(
            settings.sendgrid_api_key.get_secret_value(), settings.email_from
        )
    return ConsoleEmailSender()
