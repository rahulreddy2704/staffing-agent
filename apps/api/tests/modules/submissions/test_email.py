"""Email apply: the recruiter's mailbox, the queued vendor email and the task that sends it."""

import uuid

import pytest
from sqlalchemy import text

from app.modules.integrations.errors import CredentialsRejectedError, ServiceUnavailableError
from app.modules.submissions import sending
from tests.modules.submissions.helpers import (
    RESUME_BYTES,
    applied,
    apply,
    bench_consultant,
    connect_mailbox,
    requirement,
)
from tests.support import API, actions, activity_rows


def _ready(client, owner, **body):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)
    return apply(client, owner, job["id"], candidate_id, **body).json()


def _send(client, owner, submission_id, **overrides):
    body = {
        "to": "srikanth@rivulettech.example",
        "subject": "Senior Java Developer – Ravi Kumar – H1B",
        "body": "Hi Srikanth,\n\nPlease find attached the resume of Ravi Kumar.",
    } | overrides
    return client.post(f"{API}/submissions/{submission_id}/email", json=body, headers=owner.headers)


def test_connecting_a_mailbox_signs_in_first_and_never_returns_the_password(
    client, owner, smtp, admin_engine
):
    mailbox = connect_mailbox(client, owner)

    assert (mailbox["smtp_host"], mailbox["smtp_port"], mailbox["security"]) == (
        "smtp.gmail.com",
        465,
        "ssl",
    )
    assert "password" not in mailbox and mailbox["has_password"] is True
    assert mailbox["verified_at"] is not None
    assert smtp.verified[0].password == "app-password-1234"
    with admin_engine.begin() as conn:
        stored = conn.execute(text("SELECT secret_encrypted FROM user_mailboxes")).scalar_one()
    assert b"app-password-1234" not in bytes(stored)
    fetched = client.get(f"{API}/me/mailbox", headers=owner.headers).json()["mailbox"]
    assert fetched["from_email"] == "riley@acme-staffing.example"
    assert "user_mailbox.connected" in actions(admin_engine, owner.agency_id)


def test_a_rejected_password_saves_nothing(client, owner, smtp):
    smtp.failures.append(CredentialsRejectedError("The mail server rejected the password."))

    response = client.put(
        f"{API}/me/mailbox",
        json={
            "from_email": "riley@acme-staffing.example",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 465,
            "security": "ssl",
            "username": "riley@acme-staffing.example",
            "password": "wrong",
        },
        headers=owner.headers,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "The mail server rejected the password."
    assert client.get(f"{API}/me/mailbox", headers=owner.headers).json() == {"mailbox": None}


def test_changing_settings_keeps_the_saved_password_for_the_same_account(client, owner, smtp):
    connect_mailbox(client, owner)

    updated = connect_mailbox(client, owner, from_name="Riley R.", password=None)
    other_account = client.put(
        f"{API}/me/mailbox",
        json={
            "from_email": "riley@zoho.example",
            "smtp_host": "smtp.zoho.com",
            "smtp_port": 587,
            "security": "starttls",
            "username": "riley@zoho.example",
        },
        headers=owner.headers,
    )

    assert updated["from_name"] == "Riley R."
    assert smtp.verified[-1].password == "app-password-1234"
    assert other_account.status_code == 400


def test_testing_and_disconnecting_the_mailbox(client, owner, smtp, admin_engine):
    connect_mailbox(client, owner)
    smtp.failures.append(ServiceUnavailableError("Couldn't reach the mail server."))

    failed = client.post(f"{API}/me/mailbox/test", headers=owner.headers).json()
    passed = client.post(f"{API}/me/mailbox/test", headers=owner.headers).json()
    removed = client.delete(f"{API}/me/mailbox", headers=owner.headers)

    assert failed["last_error"] == "Couldn't reach the mail server."
    assert passed["last_error"] is None
    assert removed.status_code == 204
    assert client.get(f"{API}/me/mailbox", headers=owner.headers).json() == {"mailbox": None}
    assert {"user_mailbox.test_failed", "user_mailbox.tested", "user_mailbox.disconnected"} <= set(
        actions(admin_engine, owner.agency_id)
    )


def test_email_apply_needs_a_connected_mailbox(client, owner):
    ready = _ready(client, owner)

    response = _send(client, owner, ready["submission"]["id"])

    assert response.status_code == 400
    assert "Connect your mailbox" in response.json()["detail"]


def test_the_vendor_email_goes_from_the_recruiters_mailbox_and_applies(
    client, owner, smtp, admin_engine
):
    connect_mailbox(client, owner)
    ready = _ready(client, owner, rate_submitted=65)
    submission_id = ready["submission"]["id"]

    response = _send(client, owner, submission_id, cc="team@acme-staffing.example")

    assert response.status_code == 202, response.text
    config, email = smtp.sent[0]
    assert config.username == "riley@acme-staffing.example"
    assert (email.from_email, email.from_name) == ("riley@acme-staffing.example", "Riley Recruiter")
    assert (email.to, email.cc) == ("srikanth@rivulettech.example", "team@acme-staffing.example")
    assert email.subject == "Senior Java Developer – Ravi Kumar – H1B"
    assert email.message_id.endswith("@acme-staffing.example>")
    [attachment] = email.attachments
    assert (attachment.filename, attachment.data) == ("Ravi Kumar - Resume.pdf", RESUME_BYTES)

    submission = client.get(f"{API}/submissions/{submission_id}", headers=owner.headers).json()
    assert (submission["status"], submission["applied_via"]) == ("applied", "email")
    assert submission["email"]["status"] == "sent"
    assert submission["email"]["resume_kind"] == "base"
    assert submission["email"]["attachment_name"] == "Ravi Kumar - Resume.pdf"
    assert {"submission.email_queued", "submission.email_sent", "submission.applied"} <= set(
        actions(admin_engine, owner.agency_id)
    )


def _queued_email_id(admin_engine) -> uuid.UUID:
    with admin_engine.begin() as conn:
        return conn.execute(
            text("SELECT id FROM submission_emails WHERE status = 'queued'")
        ).scalar_one()


def test_a_mail_server_outage_is_retried_then_sent(client, owner, smtp, monkeypatch, admin_engine):
    monkeypatch.setattr(sending, "_enqueue", lambda *args: None)
    connect_mailbox(client, owner)
    ready = _ready(client, owner)
    _send(client, owner, ready["submission"]["id"])
    email_id, agency_id = _queued_email_id(admin_engine), uuid.UUID(owner.agency_id)
    smtp.failures += [ServiceUnavailableError("down"), ServiceUnavailableError("down")]

    for attempt in (0, 1):
        with pytest.raises(sending.TransientSendError):
            sending.send_queued_email(agency_id, email_id, attempt=attempt)
    sending.send_queued_email(agency_id, email_id, attempt=2)

    submission = client.get(
        f"{API}/submissions/{ready['submission']['id']}", headers=owner.headers
    ).json()
    assert submission["status"] == "applied"
    assert len(smtp.sent) == 1


def test_an_outage_that_outlasts_the_retries_fails_the_email_and_keeps_it_ready(
    client, owner, smtp, monkeypatch, admin_engine
):
    monkeypatch.setattr(sending, "_enqueue", lambda *args: None)
    connect_mailbox(client, owner)
    ready = _ready(client, owner)
    _send(client, owner, ready["submission"]["id"])
    smtp.failures.append(ServiceUnavailableError("Couldn't reach the mail server."))

    last = sending.MAX_ATTEMPTS - 1
    sending.send_queued_email(
        uuid.UUID(owner.agency_id), _queued_email_id(admin_engine), attempt=last
    )

    submission = client.get(
        f"{API}/submissions/{ready['submission']['id']}", headers=owner.headers
    ).json()
    assert submission["status"] == "ready"
    assert submission["email"]["status"] == "failed"
    assert submission["email"]["error"] == "Couldn't reach the mail server."
    assert smtp.sent == []
    mailbox = client.get(f"{API}/me/mailbox", headers=owner.headers).json()["mailbox"]
    assert mailbox["last_error"] == "Couldn't reach the mail server."
    assert "submission.email_failed" in actions(admin_engine, owner.agency_id)


def test_the_task_retries_a_transient_failure(monkeypatch):
    from celery.exceptions import Retry

    from app.modules.submissions.tasks import send_vendor_email

    def unreachable(*args, **kwargs):
        raise sending.TransientSendError("down")

    monkeypatch.setattr(sending, "send_queued_email", unreachable)
    with pytest.raises(Retry):
        send_vendor_email.apply(args=(str(uuid.uuid4()), str(uuid.uuid4())))


def test_a_rejected_login_fails_at_once_and_can_be_sent_again(client, owner, smtp):
    connect_mailbox(client, owner)
    ready = _ready(client, owner)
    smtp.failures.append(CredentialsRejectedError("The mail server rejected the password."))

    _send(client, owner, ready["submission"]["id"])
    retried = _send(client, owner, ready["submission"]["id"])

    assert retried.status_code == 202
    assert retried.json()["status"] == "applied"
    assert len(smtp.sent) == 1


def test_the_email_is_not_sent_if_the_end_client_got_the_consultant_meanwhile(
    client, owner, smtp, monkeypatch, admin_engine
):
    """Rule 18 is checked again by the task, right before sending."""
    monkeypatch.setattr(sending, "_enqueue", lambda *args: None)
    connect_mailbox(client, owner)
    job = requirement(client, owner)
    other = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    candidate_id = bench_consultant(owner)
    ready = apply(client, owner, job["id"], candidate_id).json()["submission"]
    _send(client, owner, ready["id"])
    applied(client, owner, other["id"], candidate_id)

    sending.send_queued_email(uuid.UUID(owner.agency_id), _queued_email_id(admin_engine))

    submission = client.get(f"{API}/submissions/{ready['id']}", headers=owner.headers).json()
    assert submission["status"] == "ready"
    assert submission["email"]["status"] == "failed"
    assert "already submitted" in submission["email"]["error"]
    assert smtp.sent == []


def test_one_email_at_a_time(client, owner, monkeypatch):
    monkeypatch.setattr(sending, "_enqueue", lambda *args: None)
    connect_mailbox(client, owner)
    ready = _ready(client, owner)

    first = _send(client, owner, ready["submission"]["id"])
    second = _send(client, owner, ready["submission"]["id"])

    assert first.status_code == 202
    assert first.json()["email"]["status"] == "queued"
    assert second.status_code == 409


@pytest.mark.parametrize("subject", ["Hello\r\nBcc: all@evil.example", "Line\nbreak"])
def test_a_subject_cannot_carry_extra_headers(client, owner, subject):
    connect_mailbox(client, owner)
    ready = _ready(client, owner)

    assert _send(client, owner, ready["submission"]["id"], subject=subject).status_code == 422


def test_an_applied_submission_is_not_emailed(client, owner):
    connect_mailbox(client, owner)
    job = requirement(client, owner)
    submission = applied(client, owner, job["id"], bench_consultant(owner))

    response = _send(client, owner, submission["id"])

    assert response.status_code == 400


def test_status_moves_after_it_went_out(client, owner, admin_engine):
    job = requirement(client, owner)
    submission = applied(client, owner, job["id"], bench_consultant(owner))
    path = f"{API}/submissions/{submission['id']}/status"

    acked = client.post(path, json={"status": "vendor_ack"}, headers=owner.headers).json()
    interview = client.post(path, json={"status": "interview"}, headers=owner.headers).json()
    rejected = client.post(
        path, json={"status": "rejected", "note": "Client hired"}, headers=owner.headers
    )

    assert acked["status"] == "vendor_ack"
    assert interview["status"] == "interview"
    assert rejected.json()["status"] == "rejected"
    moves = [
        (row["metadata"]["from"], row["metadata"]["to"])
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["action"] == "submission.status_changed"
    ]
    assert sorted(moves) == sorted(
        [("applied", "vendor_ack"), ("vendor_ack", "interview"), ("interview", "rejected")]
    )


def test_status_moves_need_it_to_have_gone_out(client, owner):
    ready = _ready(client, owner)
    path = f"{API}/submissions/{ready['submission']['id']}/status"

    assert client.post(path, json={"status": "interview"}, headers=owner.headers).status_code == 400
    assert client.post(path, json={"status": "ready"}, headers=owner.headers).status_code == 400
    assert client.post(path, json={"status": "withdrawn"}, headers=owner.headers).status_code == 400


def test_a_withdrawn_submission_stays_withdrawn(client, owner):
    job = requirement(client, owner)
    submission = applied(client, owner, job["id"], bench_consultant(owner))
    client.post(
        f"{API}/submissions/{submission['id']}/withdraw",
        json={"reason": "Took another offer"},
        headers=owner.headers,
    )

    response = client.post(
        f"{API}/submissions/{submission['id']}/status",
        json={"status": "interview"},
        headers=owner.headers,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "This submission was withdrawn."
