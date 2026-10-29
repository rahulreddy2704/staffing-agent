"""Opt-in Hyperswitch FauxPay sandbox check; see docs/hyperswitch-testing.md."""

import os
import sys
import uuid
from datetime import UTC, datetime

import httpx

SANDBOX = "https://sandbox.hyperswitch.io"


def response_body(response: httpx.Response) -> dict:
    response.raise_for_status()
    try:
        body = response.json()
    except ValueError:
        raise ValueError("Sandbox returned invalid JSON.") from None
    if not isinstance(body, dict):
        raise ValueError("Sandbox returned an invalid response object.")
    return body


def run(client: httpx.Client, profile_id: str) -> None:
    successful_payment = None
    for label, number, expected in (
        ("payment", "4242424242424242", "succeeded"),
        ("decline", "4000000000000002", "failed"),
    ):
        payment_id = "pay_" + uuid.uuid4().hex[:26]
        response = client.post(
            f"{SANDBOX}/payments",
            json={
                "payment_id": payment_id,
                "profile_id": profile_id,
                "amount": 100,
                "currency": "USD",
                "connector": ["fauxpay"],
                "confirm": True,
                "capture_method": "automatic",
                "authentication_type": "no_three_ds",
                "payment_method": "card",
                "payment_method_data": {
                    "card": {
                        "card_number": number,
                        "card_exp_month": "12",
                        "card_exp_year": str(datetime.now(UTC).year + 2),
                        "card_holder_name": "Sandbox Test",
                        "card_cvc": "123",
                    }
                },
            },
        )
        # Connector declines can return HTTP 400; verify the recorded payment itself.
        if label == "decline" and response.status_code == 400:
            response = client.get(f"{SANDBOX}/payments/{payment_id}", params={"force_sync": "true"})
        body = response_body(response)
        if any(
            body.get(key) != value
            for key, value in {
                "payment_id": payment_id,
                "connector": "fauxpay",
                "status": expected,
                "amount": 100,
                "currency": "USD",
            }.items()
        ):
            raise ValueError(f"Unexpected {label} outcome; inspect the sandbox dashboard.")
        if label == "decline":
            message = body.get("error_message")
            if not isinstance(message, str) or "declin" not in message.lower():
                raise ValueError("Failed payment was not a confirmed card decline.")
        if label == "payment":
            successful_payment = payment_id
        print(f"PASS: {label}")

    refund_id = "ref_" + uuid.uuid4().hex[:26]
    body = response_body(
        client.post(
            f"{SANDBOX}/refunds",
            json={
                "refund_id": refund_id,
                "payment_id": successful_payment,
                "amount": 100,
                "refund_type": "instant",
            },
        )
    )
    if any(
        body.get(key) != value
        for key, value in {
            "refund_id": refund_id,
            "payment_id": successful_payment,
            "connector": "fauxpay",
            "status": "succeeded",
            "amount": 100,
            "currency": "USD",
        }.items()
    ):
        raise ValueError("Refund did not complete; inspect the sandbox dashboard.")
    print("PASS: full refund")


def main() -> int:
    api_key = os.environ.get("HYPERSWITCH_SANDBOX_API_KEY", "").strip()
    profile_id = os.environ.get("HYPERSWITCH_SANDBOX_PROFILE_ID", "").strip()
    if not api_key or not profile_id:
        print(
            "Set HYPERSWITCH_SANDBOX_API_KEY and HYPERSWITCH_SANDBOX_PROFILE_ID; "
            "see docs/hyperswitch-testing.md.",
            file=sys.stderr,
        )
        return 2
    try:
        with httpx.Client(
            headers={"api-key": api_key}, timeout=20.0, follow_redirects=False
        ) as client:
            run(client, profile_id)
    except httpx.HTTPError as exc:
        detail = (
            f"HTTP {exc.response.status_code}"
            if isinstance(exc, httpx.HTTPStatusError)
            else type(exc).__name__
        )
        print(f"FAIL: sandbox request ({detail}); inspect the dashboard.", file=sys.stderr)
        return 1
    except ValueError:
        print("FAIL: sandbox validation; inspect configuration and dashboard.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
