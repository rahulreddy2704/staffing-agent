import base64
import hashlib
import hmac
import json
from urllib.parse import parse_qs

import httpx
import pytest

from app.modules.integrations.email_sender import EmailMessage, SendGridEmailSender
from app.modules.integrations.inbound_sms import (
    parse_inbound,
    parse_status,
    signature,
    valid_signature,
)
from app.modules.integrations.sms_sender import (
    SmsDeliveryError,
    SmsMessage,
    SmsRejectedError,
    SmsUncertainError,
    TwilioSmsSender,
)


def _twilio(status: int, body: dict) -> tuple[TwilioSmsSender, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return TwilioSmsSender("AC1", "tok", client=client), seen


def test_twilio_sends_from_the_agency_number():
    sender, seen = _twilio(201, {"sid": "SM123"})
    sid = sender.send(SmsMessage("+15125550101", "+15125550100", "Hi", "https://x/status"))
    assert sid == "SM123"
    form = parse_qs(seen[0].content.decode())
    assert form == {
        "To": ["+15125550101"],
        "From": ["+15125550100"],
        "Body": ["Hi"],
        "StatusCallback": ["https://x/status"],
    }
    assert seen[0].url.path == "/2010-04-01/Accounts/AC1/Messages.json"


def test_twilio_errors():
    with pytest.raises(SmsRejectedError) as rejected:
        _twilio(400, {"code": 21610, "message": "unsubscribed"})[0].send(
            SmsMessage("+1", "+1", "x")
        )
    assert rejected.value.code == 21610
    with pytest.raises(SmsDeliveryError):
        _twilio(503, {})[0].send(SmsMessage("+1", "+1", "x"))


def test_webhook_parsing_and_signatures():
    sms = parse_inbound(
        {"MessageSid": "SM1", "From": "(512) 555-0101", "To": "+15125550100", "Body": "Yes"}
    )
    assert sms is not None and sms.from_number == "+15125550101" and sms.body == "Yes"
    assert parse_inbound({"Body": "no id"}) is None
    update = parse_status(
        {"MessageSid": "SM1", "MessageStatus": "Delivered", "From": "+15125550100"}
    )
    assert update is not None and update.status == "delivered"
    # The URL, then each parameter's name and value sorted by name, HMAC-SHA1 with the token.
    params = [("To", "+18005551212"), ("CallSid", "CA1234567890ABCDE"), ("Digits", "1234")]
    url = "https://mycompany.com/myapp.php?foo=1&bar=2"
    payload = url + "CallSidCA1234567890ABCDEDigits1234To+18005551212"
    digest = hmac.new(b"12345", payload.encode(), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode()
    assert signature(url, params, "12345") == expected
    assert valid_signature(url, params, expected, "12345")
    assert not valid_signature(url, params, None, "12345")


def test_sendgrid_sends_reply_to_and_headers():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(202, headers={"X-Message-Id": "sg-1"})

    sender = SendGridEmailSender(
        "key",
        "StaffPilot <no-reply@x.io>",
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    message = EmailMessage(
        to="a@b.io",
        subject="Hi",
        text="Body",
        from_address="Olivia at Acme <outreach@x.io>",
        reply_to="reply+abc@in.x.io",
        headers={"List-Unsubscribe": "<mailto:u@x.io>"},
    )
    assert sender.send(message) == "sg-1"
    payload = json.loads(seen[0].content)
    assert payload["from"] == {"email": "outreach@x.io", "name": "Olivia at Acme"}
    assert payload["reply_to"] == {"email": "reply+abc@in.x.io"}
    assert payload["headers"] == {"List-Unsubscribe": "<mailto:u@x.io>"}


def _raising(error: type[httpx.HTTPError]) -> TwilioSmsSender:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("boom", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return TwilioSmsSender("AC1", "tok", client=client)


def test_only_texts_twilio_never_got_count_as_retryable():
    text = SmsMessage("+15125550101", "+15125550100", "Hi")
    # Never reached Twilio: safe to retry.
    with pytest.raises(SmsDeliveryError) as refused:
        _raising(httpx.ConnectError).send(text)
    assert not isinstance(refused.value, SmsUncertainError)
    with pytest.raises(SmsDeliveryError) as limited:
        _twilio(429, {})[0].send(text)
    assert not isinstance(limited.value, SmsUncertainError)
    # May have gone out: never retried by outreach.
    with pytest.raises(SmsUncertainError):
        _raising(httpx.ReadTimeout).send(text)
    with pytest.raises(SmsUncertainError):
        _twilio(503, {})[0].send(text)
    # Accepted without an id: sent, not an error.
    assert _twilio(201, {})[0].send(text) is None


def test_twilio_number_ownership():
    sender, seen = _twilio(200, {"incoming_phone_numbers": [{"phone_number": "+15125550100"}]})
    assert sender.owns_number("+15125550100") is True
    assert seen[0].url.path == "/2010-04-01/Accounts/AC1/IncomingPhoneNumbers.json"
    assert seen[0].url.params["PhoneNumber"] == "+15125550100"
    assert _twilio(200, {"incoming_phone_numbers": []})[0].owns_number("+15125550100") is False


def test_only_an_exact_number_counts_as_owned():
    partial = {"incoming_phone_numbers": [{"phone_number": "+15125550100"}]}
    assert _twilio(200, partial)[0].owns_number("+1512555010") is False
