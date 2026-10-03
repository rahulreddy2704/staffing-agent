import json
import logging

import httpx
import pytest

from app.modules.integrations.email_sender import (
    ConsoleEmailSender,
    EmailDeliveryError,
    EmailMessage,
    EmailRejectedError,
    EmailUncertainError,
    SendGridEmailSender,
    get_email_sender,
)

MESSAGE = EmailMessage(to="ana@example.com", subject="Hi", text="Plain body", html="<p>Body</p>")


def _sendgrid(handler) -> SendGridEmailSender:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return SendGridEmailSender("SG.test-key", "StaffPilot <no-reply@staffpilot.io>", client=client)


def test_console_sender_logs_the_email(caplog):
    with caplog.at_level(logging.INFO):
        ConsoleEmailSender().send(MESSAGE)
    assert "ana@example.com" in caplog.text
    assert "Plain body" in caplog.text


def test_sendgrid_sends_the_expected_request():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(202)

    _sendgrid(handler).send(MESSAGE)
    request = seen[0]
    assert str(request.url) == SendGridEmailSender.API_URL
    assert request.headers["Authorization"] == "Bearer SG.test-key"
    payload = json.loads(request.content)
    assert payload["from"] == {"email": "no-reply@staffpilot.io", "name": "StaffPilot"}
    assert payload["personalizations"] == [{"to": [{"email": "ana@example.com"}]}]
    assert [c["type"] for c in payload["content"]] == ["text/plain", "text/html"]
    # One-time links must not be rewritten through SendGrid's click-tracking redirect.
    assert payload["tracking_settings"]["click_tracking"] == {"enable": False, "enable_text": False}


def test_sendgrid_maybe_sent_failures_are_uncertain():
    with pytest.raises(EmailUncertainError):
        _sendgrid(lambda request: httpx.Response(502, text="bad gateway")).send(MESSAGE)

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(EmailUncertainError):
        _sendgrid(timeout).send(MESSAGE)
    with pytest.raises(EmailDeliveryError) as limited:
        _sendgrid(lambda request: httpx.Response(429, text="slow down")).send(MESSAGE)
    assert not isinstance(limited.value, EmailUncertainError)


@pytest.mark.parametrize(
    "status,error",
    [(500, EmailDeliveryError), (429, EmailDeliveryError), (400, EmailRejectedError)],
)
def test_sendgrid_failures_are_classified(status, error):
    with pytest.raises(error):
        _sendgrid(lambda request: httpx.Response(status, text="nope")).send(MESSAGE)


def test_sendgrid_network_errors_are_retryable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(EmailDeliveryError):
        _sendgrid(handler).send(MESSAGE)


def test_backend_selection(configure):
    configure(email_backend="console")
    assert isinstance(get_email_sender(), ConsoleEmailSender)
    configure(email_backend="sendgrid", sendgrid_api_key="SG.key")
    assert isinstance(get_email_sender(), SendGridEmailSender)
