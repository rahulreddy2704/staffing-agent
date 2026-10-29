import json
from datetime import UTC, datetime

import httpx
import pytest

from scripts import hyperswitch_smoke as smoke


def sandbox_handler(request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content)
    if request.url.path == "/refunds":
        body = {**payload, "connector": "fauxpay", "status": "succeeded", "currency": "USD"}
    else:
        declined = payload["payment_method_data"]["card"]["card_number"] == "4000000000000002"
        body = {
            "payment_id": payload["payment_id"],
            "amount": 100,
            "currency": "USD",
            "connector": "fauxpay",
            "status": "failed" if declined else "succeeded",
            "error_message": "Card declined" if declined else None,
        }
    return httpx.Response(200, json=body)


def test_success_decline_refund_requests_stay_in_sandbox(capsys):
    seen = []

    def handler(request):
        seen.append(request)
        assert request.method == "POST"
        assert request.url.scheme == "https"
        assert request.url.host == "sandbox.hyperswitch.io"
        assert request.headers["api-key"] == "sandbox-key"
        return sandbox_handler(request)

    with httpx.Client(
        headers={"api-key": "sandbox-key"}, transport=httpx.MockTransport(handler)
    ) as client:
        smoke.run(client, "pro_test")
    payments = [json.loads(request.content) for request in seen[:2]]
    for payload in payments:
        assert payload["connector"] == ["fauxpay"]
        assert payload["profile_id"] == "pro_test"
        assert payload["amount"] == 100 and payload["currency"] == "USD"
        assert payload["confirm"] is True
        assert payload["capture_method"] == "automatic"
        assert payload["authentication_type"] == "no_three_ds"
        assert len(payload["payment_id"]) == 30
        assert int(payload["payment_method_data"]["card"]["card_exp_year"]) > datetime.now(UTC).year
    assert payments[0]["payment_id"] != payments[1]["payment_id"]
    refund = json.loads(seen[2].content)
    assert seen[2].url.path == "/refunds"
    assert refund["payment_id"] == payments[0]["payment_id"]
    assert refund["amount"] == 100 and refund["refund_type"] == "instant"
    assert len(refund["refund_id"]) == 30
    assert capsys.readouterr().out == "PASS: payment\nPASS: decline\nPASS: full refund\n"


def test_http_400_decline_requires_recorded_card_decline():
    declined_body = None
    retrieved = False

    def handler(request):
        nonlocal declined_body, retrieved
        if request.method == "GET":
            retrieved = True
            assert request.url.path == f"/payments/{declined_body['payment_id']}"
            assert request.url.params["force_sync"] == "true"
            return httpx.Response(200, json=declined_body)
        result = sandbox_handler(request)
        if result.json()["status"] == "failed":
            declined_body = result.json()
            return httpx.Response(400, json={"error": {"message": "Card declined"}})
        return result

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        smoke.run(client, "pro_test")
    assert retrieved


@pytest.mark.parametrize("status", [302, 400, 401, 403, 429, 500])
def test_http_errors_are_never_successful_payments(status):
    def handler(request):
        return httpx.Response(status, headers={"location": "https://example.com"})

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(httpx.HTTPStatusError),
    ):
        smoke.run(client, "pro_test")


@pytest.mark.parametrize(
    ("index", "changes"),
    [
        (0, {"status": "processing"}),
        (0, {"connector": "stripe"}),
        (0, {"amount": 200}),
        (0, {"currency": "EUR"}),
        (0, {"payment_id": "unrelated"}),
        (1, {"status": "succeeded"}),
        (1, {"error_message": "Invalid connector configuration"}),
        (1, {"error_message": {"declined": True}}),
        (1, {"error_message": ["Card declined"]}),
        (2, {"status": "pending"}),
        (2, {"payment_id": "unrelated"}),
        (2, {"refund_id": "unrelated"}),
        (2, {"amount": 50}),
    ],
)
def test_wrong_or_pending_outcomes_fail(index, changes):
    seen = []

    def handler(request):
        body = sandbox_handler(request).json()
        if len(seen) == index:
            body.update(changes)
        seen.append(request)
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(handler)) as client,
        pytest.raises(ValueError),
    ):
        smoke.run(client, "pro_test")
    assert len(seen) == index + 1


@pytest.mark.parametrize("content", [b"not json", b"[]", b"null"])
def test_malformed_response_fails(content):
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=content))
        ) as client,
        pytest.raises(ValueError, match="invalid"),
    ):
        smoke.run(client, "pro_test")


@pytest.mark.parametrize("missing", ["API_KEY", "PROFILE_ID"])
def test_missing_credentials_exit_before_network(monkeypatch, missing, capsys):
    monkeypatch.setenv("HYPERSWITCH_SANDBOX_API_KEY", "secret")
    monkeypatch.setenv("HYPERSWITCH_SANDBOX_PROFILE_ID", "pro_test")
    monkeypatch.setenv(f"HYPERSWITCH_SANDBOX_{missing}", "  ")

    def unexpected_client(**kwargs):
        pytest.fail("Missing credentials must not open an HTTP client")

    monkeypatch.setattr(smoke.httpx, "Client", unexpected_client)
    assert smoke.main() == 2
    assert "secret" not in capsys.readouterr().err


@pytest.mark.parametrize("failure", ["http", "timeout", "validation"])
def test_main_uses_bounded_client_and_sanitizes_failures(monkeypatch, failure, capsys):
    monkeypatch.setenv("HYPERSWITCH_SANDBOX_API_KEY", "secret-not-for-logs")
    monkeypatch.setenv("HYPERSWITCH_SANDBOX_PROFILE_ID", "pro_test")

    def handler(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("secret-not-for-logs", request=request)
        if failure == "validation":
            raise ValueError("secret-not-for-logs")
        return httpx.Response(401, json={"client_secret": "secret-not-for-logs"})

    real_client = httpx.Client

    def client_factory(**kwargs):
        assert kwargs["timeout"] == 20.0
        assert kwargs["follow_redirects"] is False
        return real_client(**kwargs, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(smoke.httpx, "Client", client_factory)
    assert smoke.main() == 1
    assert "secret-not-for-logs" not in capsys.readouterr().err
