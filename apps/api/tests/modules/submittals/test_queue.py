"""The approval queue: preview, edit, approve (email or download), reject, and the status
afterwards. Done when: approve -> email sent -> activity logged -> status updated."""

from app.modules.candidates import extract
from tests.fakes import FakeLLM
from tests.modules.submissions.helpers import connect_mailbox
from tests.modules.submittals.helpers import (
    CONTACT_EMAIL,
    call,
    candidate,
    client_company,
    client_job,
    fit_answer,
    make,
)
from tests.support import actions, invite_and_accept


def _pending(client, account, **job):
    company = client_company(client, account)
    made = client_job(client, account, company["id"], **job)
    return make(client, account, made["id"], candidate(account), rate_submitted="95")


def test_approve_emails_the_client_logs_it_and_marks_it_sent(client, owner, smtp, admin_engine):
    connect_mailbox(client, owner)
    pack = _pending(client, owner)
    queue = call(client, owner, "GET", "")
    assert queue["pending"] == 1 and [item["id"] for item in queue["items"]] == [pack["id"]]
    draft = call(client, owner, "GET", f"/{pack['id']}")["email_draft"]
    assert draft["from_email"] == "riley@acme-staffing.example"

    sent = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        delivery="email",
        version=pack["version"],
        to=draft["to"],
        subject=draft["subject"],
        body=draft["body"],
    )

    (config, email) = smtp.sent[0]
    assert len(smtp.sent) == 1 and email.to == "priya@contoso.example"
    assert email.from_email == "riley@acme-staffing.example" and email.text == draft["body"]
    (attachment,) = email.attachments
    assert attachment.filename == "Ravi Kumar - Senior Java Developer.pdf"
    attached = extract.extract_text(attachment.data, "pdf")
    assert "Ravi Kumar" in attached and CONTACT_EMAIL not in attached
    assert sent["status"] == "applied" and sent["client_status"] == "sent"
    assert sent["sent_at"] is not None and sent["time_to_submit_seconds"] >= 0
    assert sent["approved_by"]["id"] == owner.user_id and sent["delivery"] == "email"
    assert sent["email"]["status"] == "sent" and sent["email"]["resume_kind"] == "submittal"
    assert sent["email_draft"] is None
    logged = actions(admin_engine, owner.agency_id)
    for action in (
        "submittal.created", "submittal.approved", "submission.email_queued",
        "submission.email_sent", "submission.applied",
    ):  # fmt: skip
        assert action in logged, action
    assert call(client, owner, "GET", "")["pending"] == 0
    assert [i["id"] for i in call(client, owner, "GET", "?status=sent")["items"]] == [pack["id"]]

    reviewing = call(client, owner, "POST", f"/{pack['id']}/status", status="client_reviewing")
    assert reviewing["status"] == "vendor_ack" and reviewing["client_status"] == "client_reviewing"
    interview = call(client, owner, "POST", f"/{pack['id']}/status", status="interview")
    assert interview["client_status"] == "interview"
    rejected = call(
        client, owner, "POST", f"/{pack['id']}/status", status="rejected", note="Filled"
    )
    assert rejected["client_status"] == "rejected"


def test_approving_for_a_portal_download_marks_it_sent(client, owner, smtp, admin_engine):
    pack = _pending(client, owner)

    sent = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        delivery="download",
        version=pack["version"],
    )

    assert sent["client_status"] == "sent" and sent["delivery"] == "download"
    assert smtp.sent == [] and sent["email"] is None
    assert "submission.applied" in actions(admin_engine, owner.agency_id)


def test_emailing_needs_a_mailbox_and_leaves_it_waiting(client, owner, smtp):
    pack = _pending(client, owner)

    refused = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        expect=400,
        delivery="email",
        version=pack["version"],
        to="priya@contoso.example",
        subject="Submittal",
        body="Hi",
    )

    assert "Connect your mailbox" in refused["detail"]
    after = call(client, owner, "GET", f"/{pack['id']}")
    assert after["status"] == "pending_approval" and after["approved_at"] is None
    call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        expect=422,
        delivery="email",
        version=pack["version"],
    )


def test_edits_must_trace_to_the_resume_and_reset_approval(client, owner, llm: FakeLLM):
    fit_answer(llm, ("Wrote unit tests with JUnit and Mockito for the payments team.", ["r0b1"]))
    pack = _pending(client, owner)
    (line,) = [item["text"] for item in pack["writeup"]["fit"]]

    invented = call(
        client,
        owner,
        "PATCH",
        f"/{pack['id']}",
        expect=400,
        fit=[line, "Led a team of 12 engineers at Goldman Sachs."],
    )
    assert invented["detail"].startswith("Line 2: Adds")

    edited = call(
        client,
        owner,
        "PATCH",
        f"/{pack['id']}",
        fit=[line, "Streamed account events to Kafka topics for reporting."],
        rate="$92/hr",
        availability="Two weeks' notice",
    )

    fit = edited["writeup"]["fit"]
    assert [item["origin"] for item in fit] == ["ai", "recruiter"]
    assert edited["writeup"]["rate"] == {"text": "$92/hr", "source": "recruiter"}
    assert edited["writeup"]["availability"]["text"] == "Two weeks' notice"
    assert "Rate: $92/hr" in edited["email_draft"]["body"]


def test_only_owners_admins_and_the_jobs_recruiter_approve(client, owner):
    recruiter = invite_and_accept(client, owner)
    pack = _pending(client, owner)

    for path in ("approve", "reject"):
        body = (
            {"delivery": "download", "version": pack["version"]}
            if path == "approve"
            else {"reason": "No"}
        )
        denied = call(client, recruiter, "POST", f"/{pack['id']}/{path}", expect=403, **body)
        assert "Only an owner, an admin or the job's recruiter" in denied["detail"]
    assert call(client, recruiter, "GET", f"/{pack['id']}")["can_approve"] is False

    own = make(
        client,
        recruiter,
        client_job(client, recruiter, client_company(client, recruiter, "Fabrikam")["id"])["id"],
        candidate(recruiter),
    )
    assert own["can_approve"] is True
    assert (
        call(
            client,
            recruiter,
            "POST",
            f"/{own['id']}/approve",
            delivery="download",
            version=own["version"],
        )["client_status"]
        == "sent"
    )


def test_rejecting_withdraws_it_before_anything_reaches_the_client(client, owner, admin_engine):
    pack = _pending(client, owner)

    rejected = call(client, owner, "POST", f"/{pack['id']}/reject", reason="Rate too high")

    assert rejected["status"] == "withdrawn" and rejected["decision_note"] == "Rate too high"
    assert rejected["sent_at"] is None and call(client, owner, "GET", "")["pending"] == 0
    assert "submittal.rejected" in actions(admin_engine, owner.agency_id)
    call(client, owner, "PATCH", f"/{pack['id']}", expect=400, rate="$1/hr")
    # Not sent, so the duplicate guard doesn't count it: the candidate can be put forward again.
    again = make(client, owner, pack["job"]["id"], pack["candidate"]["id"])
    assert again["id"] != pack["id"] and again["status"] == "pending_approval"


def test_bs5_paths_cant_send_a_submittal_before_approval(client, owner, smtp):
    connect_mailbox(client, owner)
    pack = _pending(client, owner)
    base = f"/api/v1/submissions/{pack['id']}"

    applied = client.post(f"{base}/applied", json={}, headers=owner.headers)
    emailed = client.post(
        f"{base}/email",
        json={"to": "priya@contoso.example", "subject": "Ravi", "body": "Hi"},
        headers=owner.headers,
    )
    moved = client.post(f"{base}/status", json={"status": "interview"}, headers=owner.headers)

    for response in (applied, emailed):
        assert response.status_code == 400 and "needs approval" in response.json()["detail"]
    assert moved.status_code == 400 and smtp.sent == []
    assert call(client, owner, "GET", f"/{pack['id']}")["status"] == "pending_approval"
