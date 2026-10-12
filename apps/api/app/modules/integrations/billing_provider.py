"""Billing provider adapter. The rest of the app talks to Stripe only through this module.

`StripeBillingProvider` calls Stripe's REST API with httpx (no SDK): form-encoded requests,
the secret key as the bearer token. `get_billing_provider()` returns None while
STRIPE_SECRET_KEY is unset, which puts every agency on the unlimited internal plan; tests
replace it with a fake.

Stripe tells us what happened by posting events to our webhook. `verify_webhook_signature()`
checks Stripe's documented scheme: the `Stripe-Signature` header carries `t=<unix time>` and
one or more `v1=<hex>` values, where v1 is HMAC-SHA256 over `"<t>.<raw body>"` keyed with the
endpoint's signing secret. A timestamp outside the tolerance is refused (replay protection).
"""

import hashlib
import hmac
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.modules.integrations.errors import (
    CredentialsRejectedError,
    RequestRejectedError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

STRIPE_API = "https://api.stripe.com/v1"


@dataclass(frozen=True, slots=True)
class CheckoutRequest:
    agency_id: uuid.UUID
    customer_id: str
    price_id: str
    seats: int
    success_url: str
    cancel_url: str
    # Keeps an unused part of our own trial: the first charge waits until then.
    trial_end: datetime | None = None


class BillingProvider(Protocol):
    def create_customer(self, *, agency_id: uuid.UUID, name: str, email: str) -> str:
        """A customer for the agency; returns the provider's customer id."""
        ...

    def create_checkout_session(self, request: CheckoutRequest) -> str:
        """A hosted checkout page for a new subscription; returns its URL."""
        ...

    def create_portal_session(self, *, customer_id: str, return_url: str) -> str:
        """The hosted page where the customer manages payment methods, invoices and the plan."""
        ...

    def set_seats(self, *, subscription_id: str, seats: int) -> None:
        """Change the quantity of the subscription's seat item (the webhook reports it back)."""
        ...


class InvalidSignatureError(Exception):
    pass


def verify_webhook_signature(
    payload: bytes, header: str | None, secret: str, *, tolerance: int, now: float | None = None
) -> None:
    """Raises InvalidSignatureError unless `header` is a fresh, valid signature of `payload`."""
    if not header:
        raise InvalidSignatureError("missing signature")
    timestamp: str | None = None
    signatures: list[str] = []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t" and timestamp is None:
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not timestamp.isdigit() or not signatures:
        raise InvalidSignatureError("malformed signature header")
    expected = hmac.new(
        secret.encode(), timestamp.encode() + b"." + payload, hashlib.sha256
    ).hexdigest()
    if not any(hmac.compare_digest(expected, candidate) for candidate in signatures):
        raise InvalidSignatureError("signature mismatch")
    # Checked after the signature, so only Stripe's own old events show up as "too old".
    if abs((time.time() if now is None else now) - int(timestamp)) > tolerance:
        raise InvalidSignatureError("timestamp outside the tolerance")


def _flatten(value: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Stripe's form encoding: {"a": {"b": [1]}} -> a[b][0]=1."""
    if isinstance(value, dict):
        return [
            pair
            for key, item in value.items()
            for pair in _flatten(item, f"{prefix}[{key}]" if prefix else str(key))
        ]
    if isinstance(value, list):
        return [
            pair
            for index, item in enumerate(value)
            for pair in _flatten(item, f"{prefix}[{index}]")
        ]
    if isinstance(value, bool):
        return [(prefix, "true" if value else "false")]
    return [(prefix, str(value))]


class StripeBillingProvider:
    def __init__(self, secret_key: str, *, client: httpx.Client | None = None) -> None:
        self._key = secret_key
        self._client = client

    def create_customer(self, *, agency_id: uuid.UUID, name: str, email: str) -> str:
        body = self._request(
            "POST",
            "/customers",
            {"name": name, "email": email, "metadata": {"agency_id": str(agency_id)}},
            idempotency_key=f"customer-{agency_id}",
        )
        return _string(body, "id")

    def create_checkout_session(self, request: CheckoutRequest) -> str:
        subscription_data: dict[str, Any] = {"metadata": {"agency_id": str(request.agency_id)}}
        if request.trial_end is not None:
            subscription_data["trial_end"] = int(request.trial_end.timestamp())
        body = self._request(
            "POST",
            "/checkout/sessions",
            {
                "mode": "subscription",
                "customer": request.customer_id,
                "client_reference_id": str(request.agency_id),
                "line_items": [{"price": request.price_id, "quantity": request.seats}],
                "subscription_data": subscription_data,
                "success_url": request.success_url,
                "cancel_url": request.cancel_url,
            },
        )
        return _string(body, "url")

    def create_portal_session(self, *, customer_id: str, return_url: str) -> str:
        body = self._request(
            "POST", "/billing_portal/sessions", {"customer": customer_id, "return_url": return_url}
        )
        return _string(body, "url")

    def set_seats(self, *, subscription_id: str, seats: int) -> None:
        subscription = self._request("GET", f"/subscriptions/{subscription_id}")
        items = (subscription.get("items") or {}).get("data") or []
        if not items or not isinstance(items[0], dict) or not items[0].get("id"):
            raise RequestRejectedError("The subscription has no seat item to change.")
        self._request(
            "POST",
            f"/subscription_items/{items[0]['id']}",
            {"quantity": seats, "proration_behavior": "create_prorations"},
        )

    def _request(
        self,
        method: str,
        path: str,
        form: dict[str, Any] | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self._key}"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        data = dict(_flatten(form)) if form else None
        try:
            if self._client is not None:
                response = self._client.request(
                    method, STRIPE_API + path, data=data, headers=headers
                )
            else:
                with httpx.Client(timeout=15.0) as client:
                    response = client.request(method, STRIPE_API + path, data=data, headers=headers)
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(f"Couldn't reach Stripe ({type(exc).__name__}).") from exc
        return _parse(response)


def _parse(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        body = {}
    if not isinstance(body, dict):
        body = {}
    if response.status_code == 401:
        raise CredentialsRejectedError("Stripe rejected the API key.")
    if response.status_code == 429 or response.status_code >= 500:
        raise ServiceUnavailableError(f"Stripe is unavailable ({response.status_code}).")
    if response.status_code >= 400:
        error = body.get("error")
        message = str(error.get("message") or "") if isinstance(error, dict) else ""
        raise RequestRejectedError(
            f"Stripe refused the request: {message[:300] or response.status_code}"
        )
    return body


def _string(body: dict[str, Any], key: str) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value:
        raise RequestRejectedError(f"Stripe's answer had no {key}.")
    return value


def get_billing_provider() -> BillingProvider | None:
    """None when Stripe isn't configured (the agency is on the internal plan)."""
    key = get_settings().stripe_secret_key
    return StripeBillingProvider(key.get_secret_value()) if key is not None else None
