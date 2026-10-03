"""Outreach email from the recruiter's own mailbox (BS5) when one is connected, with replies
still routed to the Inbox; the outreach address otherwise."""

import pytest

from app.modules.integrations.errors import CredentialsRejectedError, ServiceUnavailableError
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import JAVA, POSTAL, contact, matched_job, messages, ready
from tests.modules.submissions.helpers import FakeSmtp, connect_mailbox
from tests.support import API, signup


@pytest.fixture(autouse=True)
def smtp(monkeypatch: pytest.MonkeyPatch) -> FakeSmtp:
    fake = FakeSmtp()
    monkeypatch.setattr("app.modules.integrations.smtp_sender.get_smtp_transport", lambda: fake)
    return fake


def _email_one(client, owner):
    ready(client, owner)
    add_candidate(owner, "Mail Only", skills=JAVA, sms_opt_in=False)
    job = matched_job(client, owner)
    return contact(client, owner, job["id"], channel="email", personalize=False)


def test_email_goes_from_the_recruiters_mailbox(client, sent, smtp, admin_engine):
    owner = signup(client)
    connect_mailbox(client, owner)
    settings = client.get(f"{API}/outreach/settings", headers=owner.headers).json()
    assert settings["email_sender"] == "mailbox"
    assert settings["email_from"] == "riley@acme-staffing.example"

    result = _email_one(client, owner)

    assert result["counts"]["email"] == 1
    assert sent.email == []  # not through the outreach address
    assert len(smtp.sent) == 1
    config, email = smtp.sent[0]
    assert config.host == "smtp.gmail.com"
    assert email.from_email == "riley@acme-staffing.example"
    assert email.from_name == "Riley Recruiter"
    assert email.reply_to is not None and email.reply_to.startswith("reply+")
    headers = dict(email.headers)
    assert headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert POSTAL in email.text and "/u/" in email.text
    assert email.message_id.endswith("@acme-staffing.example>")

    [message] = messages(admin_engine, owner.agency_id)
    assert message["status"] == "sent"
    assert message["provider_message_id"] == email.message_id
    assert message["from_address"] == "Riley Recruiter <riley@acme-staffing.example>"
    assert email.reply_to == f"reply+{message['reply_token']}@inbound.staffpilot.local"
    mailbox = client.get(f"{API}/me/mailbox", headers=owner.headers).json()["mailbox"]
    assert mailbox["last_used_at"] is not None


def test_without_a_mailbox_email_uses_the_outreach_address(client, sent, smtp):
    owner = signup(client)
    settings = client.get(f"{API}/outreach/settings", headers=owner.headers).json()
    assert settings["email_sender"] == "platform"

    _email_one(client, owner)

    assert smtp.sent == []
    assert len(sent.email) == 1


def test_a_rejected_mailbox_fails_the_message_and_says_why(client, sent, smtp, admin_engine):
    owner = signup(client)
    connect_mailbox(client, owner)
    smtp.failures.append(CredentialsRejectedError("The mail server rejected the password."))

    _email_one(client, owner)

    [message] = messages(admin_engine, owner.agency_id)
    assert message["status"] == "failed"
    assert message["error"] == "The mail server rejected the password."
    assert sent.email == []
    mailbox = client.get(f"{API}/me/mailbox", headers=owner.headers).json()["mailbox"]
    assert mailbox["last_error"] == "The mail server rejected the password."


def test_a_busy_mail_server_is_retried(client, sent, smtp, admin_engine):
    owner = signup(client)
    connect_mailbox(client, owner)
    smtp.failures.append(ServiceUnavailableError("The mail server asked to try again later."))

    _email_one(client, owner)

    [message] = messages(admin_engine, owner.agency_id)
    assert message["status"] == "sent"
    assert len(smtp.sent) == 1
