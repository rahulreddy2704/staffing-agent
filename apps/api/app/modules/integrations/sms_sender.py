"""Outbound SMS adapter. The rest of the app sends texts only through get_sms_sender().

`console` (the default) writes texts to the log; `twilio` sends them with Twilio's Messages API
from the agency's own number. Consent, quiet hours and opt-outs are checked before this is
called (app/modules/outreach/compliance.py); this module only delivers.
"""

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

# Twilio error codes that mean "never text this number again" rather than "try later".
UNSUBSCRIBED_CODE = 21610  # the recipient replied STOP to this sender
INVALID_NUMBER_CODES = frozenset({21211, 21614, 21612})


@dataclass(frozen=True, slots=True)
class SmsMessage:
    to: str
    sender: str
    body: str
    # Twilio posts delivery updates here.
    status_callback: str | None = None


class SmsDeliveryError(Exception):
    """Twilio didn't take the text (no connection, rate limited). Safe to retry."""


class SmsUncertainError(SmsDeliveryError):
    """The request may have reached Twilio (timeout after sending, 5xx). Retrying could
    text the candidate twice, so outreach doesn't."""


class SmsRejectedError(Exception):
    """The provider refused the text (bad number, unsubscribed recipient). Don't retry."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class SmsSender(Protocol):
    def send(self, message: SmsMessage) -> str | None:
        """Send and return the provider's message id (None if it didn't give one)."""
        ...

    def owns_number(self, number: str) -> bool:
        """Whether `number` is one of the account's own numbers (agencies text from them)."""
        ...


class ConsoleSmsSender:
    """Development sender: logs the text instead of sending it."""

    def send(self, message: SmsMessage) -> str:
        logger.info(
            "sms (console backend)\nFrom: %s\nTo: %s\n\n%s",
            message.sender,
            message.to,
            message.body,
        )
        return f"console-{uuid.uuid4().hex}"

    def owns_number(self, number: str) -> bool:
        return True


class TwilioSmsSender:
    API_URL = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
    NUMBERS_URL = "https://api.twilio.com/2010-04-01/Accounts/{sid}/IncomingPhoneNumbers.json"

    def __init__(
        self, account_sid: str, auth_token: str, *, client: httpx.Client | None = None
    ) -> None:
        self._sid = account_sid
        self._token = auth_token
        self._client = client

    def send(self, message: SmsMessage) -> str | None:
        if self._client is not None:
            return self._send(self._client, message)
        with httpx.Client(timeout=10.0) as client:
            return self._send(client, message)

    def owns_number(self, number: str) -> bool:
        if self._client is not None:
            return self._owns(self._client, number)
        with httpx.Client(timeout=10.0) as client:
            return self._owns(client, number)

    def _owns(self, client: httpx.Client, number: str) -> bool:
        try:
            response = client.get(
                self.NUMBERS_URL.format(sid=self._sid),
                params={"PhoneNumber": number},
                auth=(self._sid, self._token),
            )
        except httpx.HTTPError as exc:
            raise SmsDeliveryError(f"Twilio request failed: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise SmsDeliveryError(f"Twilio returned {response.status_code}")
        numbers = _json(response).get("incoming_phone_numbers")
        # Twilio's PhoneNumber filter also matches partial numbers; only an exact one counts.
        return isinstance(numbers, list) and any(
            isinstance(item, dict) and item.get("phone_number") == number for item in numbers
        )

    def _send(self, client: httpx.Client, message: SmsMessage) -> str | None:
        form = {"To": message.to, "From": message.sender, "Body": message.body}
        if message.status_callback:
            form["StatusCallback"] = message.status_callback
        try:
            response = client.post(
                self.API_URL.format(sid=self._sid), data=form, auth=(self._sid, self._token)
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise SmsDeliveryError(f"Couldn't reach Twilio: {type(exc).__name__}") from exc
        except httpx.HTTPError as exc:
            raise SmsUncertainError(
                f"Twilio didn't answer ({type(exc).__name__}); the text may have gone out"
            ) from exc
        if response.status_code == 429:
            raise SmsDeliveryError("Twilio rate limited the text")
        if response.status_code >= 500:
            raise SmsUncertainError(
                f"Twilio returned {response.status_code}; the text may have gone out"
            )
        body = _json(response)
        if response.status_code >= 400:
            code = body.get("code") if isinstance(body.get("code"), int) else None
            raise SmsRejectedError(
                f"Twilio rejected the text ({response.status_code}, code {code}):"
                f" {str(body.get('message') or '')[:300]}",
                code,
            )
        sid = body.get("sid")
        # Accepted (2xx): it's on its way even without an id, so never send it again.
        return sid if isinstance(sid, str) and sid else None


def _json(response: httpx.Response) -> dict[str, object]:
    try:
        data = response.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def get_sms_sender() -> SmsSender:
    settings = get_settings()
    if settings.sms_backend == "twilio":
        if not settings.twilio_account_sid or settings.twilio_auth_token is None:
            raise RuntimeError(
                "SMS_BACKEND=twilio requires TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN"
            )
        return TwilioSmsSender(
            settings.twilio_account_sid, settings.twilio_auth_token.get_secret_value()
        )
    return ConsoleSmsSender()
