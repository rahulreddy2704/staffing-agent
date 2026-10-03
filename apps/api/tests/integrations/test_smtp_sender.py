"""The SMTP sender against a fake smtplib: the message it builds and the errors it reports."""

import smtplib
import socket

import pytest

from app.modules.integrations import smtp_sender
from app.modules.integrations.errors import (
    CredentialsRejectedError,
    DeliveryUncertainError,
    RequestRejectedError,
    ServiceUnavailableError,
)
from app.modules.integrations.smtp_sender import (
    Attachment,
    OutgoingEmail,
    SmtpConfig,
    SmtplibTransport,
    build_message,
)

CONFIG = SmtpConfig("smtp.gmail.com", 465, "ssl", "riley@acme.example", "app-password")
EMAIL = OutgoingEmail(
    from_email="riley@acme.example",
    from_name="Riley Recruiter",
    to="vendor@rivulet.example",
    cc="team@acme.example",
    subject="Java Developer – Ravi Kumar",
    text="Hi,\n\nResume attached.",
    message_id="<abc@acme.example>",
    attachments=(Attachment("Ravi Kumar.pdf", "application/pdf", b"%PDF-1.4"),),
)


class FakeSMTP:
    instances: list["FakeSMTP"] = []
    fail_login: Exception | None = None
    fail_send: Exception | None = None

    def __init__(self, host, port, timeout=None, context=None):  # noqa: ANN001
        self.host, self.port = host, port
        self.logged_in: tuple[str, str] | None = None
        self.sent = []
        self.started_tls = False
        FakeSMTP.instances.append(self)

    def starttls(self, context=None):  # noqa: ANN001
        self.started_tls = True

    def login(self, username, password):  # noqa: ANN001
        if FakeSMTP.fail_login:
            raise FakeSMTP.fail_login
        self.logged_in = (username, password)

    def send_message(self, message):  # noqa: ANN001
        if FakeSMTP.fail_send:
            raise FakeSMTP.fail_send
        self.sent.append(message)

    def quit(self):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def fake_smtplib(monkeypatch):
    FakeSMTP.instances, FakeSMTP.fail_login, FakeSMTP.fail_send = [], None, None
    monkeypatch.setattr(smtp_sender.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(smtp_sender.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def test_the_message_has_the_headers_and_the_resume():
    message = build_message(EMAIL)

    assert message["From"] == "Riley Recruiter <riley@acme.example>"
    assert (message["To"], message["Cc"]) == ("vendor@rivulet.example", "team@acme.example")
    assert message["Message-ID"] == "<abc@acme.example>"
    [attachment] = list(message.iter_attachments())
    assert attachment.get_filename() == "Ravi Kumar.pdf"
    assert attachment.get_content_type() == "application/pdf"
    assert attachment.get_content() == b"%PDF-1.4"


def test_sending_signs_in_and_sends():
    SmtplibTransport().send(CONFIG, EMAIL)

    [conn] = FakeSMTP.instances
    assert conn.logged_in == ("riley@acme.example", "app-password")
    assert conn.sent[0]["Subject"] == "Java Developer – Ravi Kumar"


def test_starttls_is_used_on_587():
    SmtplibTransport().verify(SmtpConfig("smtp.zoho.com", 587, "starttls", "r", "p"))

    assert FakeSMTP.instances[0].started_tls is True


def test_a_wrong_password_is_reported_as_such():
    FakeSMTP.fail_login = smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password")

    with pytest.raises(CredentialsRejectedError, match="app password"):
        SmtplibTransport().verify(CONFIG)


def test_an_unknown_host_and_an_unreachable_one(monkeypatch):
    def unknown(*args, **kwargs):
        raise socket.gaierror("nodename nor servname provided")

    monkeypatch.setattr(smtp_sender.smtplib, "SMTP_SSL", unknown)
    with pytest.raises(RequestRejectedError, match="Couldn't find"):
        SmtplibTransport().verify(CONFIG)

    def refused(*args, **kwargs):
        raise ConnectionRefusedError()

    monkeypatch.setattr(smtp_sender.smtplib, "SMTP_SSL", refused)
    with pytest.raises(ServiceUnavailableError, match="Couldn't reach"):
        SmtplibTransport().verify(CONFIG)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            smtplib.SMTPRecipientsRefused({"vendor@rivulet.example": (550, b"no such user")}),
            RequestRejectedError,
        ),
        (smtplib.SMTPSenderRefused(553, b"not yours", "riley@acme.example"), RequestRejectedError),
        (smtplib.SMTPDataError(451, b"try later"), ServiceUnavailableError),
        (smtplib.SMTPDataError(554, b"spam"), RequestRejectedError),
        # Dropped after the message was handed over: it may have been delivered.
        (smtplib.SMTPServerDisconnected("gone"), DeliveryUncertainError),
    ],
)
def test_send_errors_map_to_what_the_recruiter_can_do(error, expected):
    FakeSMTP.fail_send = error

    with pytest.raises(expected) as caught:
        SmtplibTransport().send(CONFIG, EMAIL)

    assert "app-password" not in caught.value.message
