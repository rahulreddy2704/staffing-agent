"""Done-when: a forwarded email creates a draft job automatically (SendGrid Inbound Parse)."""

import json

import pytest

from tests.modules.candidates.helpers import docx_bytes, pdf_bytes
from tests.modules.jobs.helpers import (
    WEBHOOK_SECRET,
    answer_with,
    email_fields,
    get_job,
    intake_address,
    job_text,
    parsed_job,
    post_email,
)
from tests.support import API, actions, signup


@pytest.fixture(autouse=True)
def webhook(configure):
    configure(inbound_webhook_secret=WEBHOOK_SECRET)


@pytest.fixture
def owner(client):
    return signup(client)


def only_job(client, account):
    items = client.get(f"{API}/jobs", headers=account.headers).json()["items"]
    assert len(items) == 1, items
    return get_job(client, account, items[0]["id"])


def forwarded(job) -> str:
    return (
        "Please find the req below, need resumes by Friday.\n\n"
        "---------- Forwarded message ---------\n"
        "From: Priya Shah <priya@contoso-health.example>\n"
        "Date: Mon, Sep 21, 2026 at 9:02 AM\n"
        "Subject: Req 4471\n\n" + job_text(job)
    )


def test_a_forwarded_email_becomes_a_parsed_draft_job(client, owner, llm, admin_engine):
    job = parsed_job()
    answer_with(llm, job)
    response = post_email(client, email_fields(intake_address(client, owner), forwarded(job)))
    assert response.status_code == 200
    assert response.json() == {"status": "created"}

    detail = only_job(client, owner)
    assert (detail["source"], detail["status"], detail["parse_status"]) == (
        "email",
        "draft",
        "parsed",
    )
    assert detail["title"] == "Senior Java Developer"
    assert detail["must_have_skills"] == ["Java", "Spring Boot", "PostgreSQL"]
    # The clock starts at the email's Date header: 09:14 -05:00.
    assert detail["received_at"].startswith("2026-09-21T14:14:00")
    assert detail["owner"] is None  # emailed jobs are unassigned until someone takes them
    assert detail["intake_email"]["from_email"] == "sam@northstar.example"
    assert detail["intake_email"]["subject"] == "Fwd: Req 4471 - Senior Java Developer"
    assert detail["intake_email"]["spf"] == "pass"
    assert detail["description_raw"].startswith("Subject: Fwd: Req 4471")
    assert "Forwarded message" in detail["description_raw"]
    logged = [a for a in actions(admin_engine, owner.agency_id) if a.startswith("job.")]
    assert sorted(logged) == ["job.created", "job.parsed"]


def test_the_same_message_twice_makes_one_job(client, owner, llm):
    job = parsed_job()
    answer_with(llm, job)
    fields = email_fields(intake_address(client, owner), forwarded(job))
    assert post_email(client, fields).json() == {"status": "created"}
    assert post_email(client, fields).json() == {"status": "duplicate"}
    assert len(client.get(f"{API}/jobs", headers=owner.headers).json()["items"]) == 1


@pytest.mark.parametrize("kind", ["pdf", "docx"])
def test_an_attached_job_description_is_read(client, owner, llm, kind):
    job = parsed_job(
        "ICU Registered Nurse", must_have_skills=["BLS", "ACLS"], nice_to_have_skills=[]
    )
    answer_with(llm, job)
    data = pdf_bytes(job_text(job)) if kind == "pdf" else docx_bytes(job_text(job))
    content_type = (
        "application/pdf"
        if kind == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    fields = email_fields(
        intake_address(client, owner),
        "Please see the attached JD, need resumes by Friday.",
        subject="New req: ICU nurse",
        attachments="1",
        **{
            "attachment-info": json.dumps(
                {"attachment1": {"filename": f"JD.{kind}", "type": content_type}}
            )
        },
    )
    response = post_email(
        client, fields, files=[("attachment1", (f"JD.{kind}", data, content_type))]
    )
    assert response.json() == {"status": "created"}
    detail = only_job(client, owner)
    assert detail["title"] == "ICU Registered Nurse"
    assert f"--- Attachment: JD.{kind} ---" in detail["description_raw"]
    assert detail["intake_email"]["attachment_names"] == [f"JD.{kind}"]


def test_an_html_only_email_is_read(client, owner, llm):
    job = parsed_job()
    answer_with(llm, job)
    html = (
        "<html><body><p>"
        + job_text(job).replace("\n", "<br>")
        + "</p><style>p{}</style></body></html>"
    )
    post_email(client, email_fields(intake_address(client, owner), "", html=html))
    assert "Spring Boot" in only_job(client, owner)["description_raw"]


def test_mail_to_an_unknown_or_old_address_is_ignored(client, owner, llm):
    job = parsed_job()
    answer_with(llm, job)
    old = intake_address(client, owner)
    client.post(f"{API}/intake-address/rotate", headers=owner.headers)
    unknown = "jobs+" + "0" * 32 + "@inbound.staffpilot.local"
    for to in (old, unknown, "someone@example.com"):
        response = post_email(
            client, email_fields(to, forwarded(job), headers=f"Message-ID: <{to}>\n")
        )
        assert response.json() == {"status": "ignored"}
    assert client.get(f"{API}/jobs", headers=owner.headers).json()["items"] == []
    new = intake_address(client, owner)
    assert post_email(client, email_fields(new, forwarded(job))).json() == {"status": "created"}


def test_the_webhook_needs_the_secret(client, owner, configure):
    fields = email_fields(intake_address(client, owner), "anything")
    assert post_email(client, fields, secret="wrong-secret").status_code == 404
    configure(inbound_webhook_secret="")  # empty means not configured: the webhook is off
    assert post_email(client, fields).status_code == 404


def test_the_daily_cap_stops_a_flood(client, owner, llm, configure):
    configure(inbound_webhook_secret=WEBHOOK_SECRET, inbound_daily_limit="2")
    job = parsed_job()
    answer_with(llm, job)
    to = intake_address(client, owner)
    outcomes = [
        post_email(
            client, email_fields(to, forwarded(job), headers=f"Message-ID: <m{i}@x>\n")
        ).json()["status"]
        for i in range(3)
    ]
    assert outcomes == ["created", "created", "limited"]


def test_an_empty_email_creates_nothing(client, owner):
    response = post_email(client, email_fields(intake_address(client, owner), "  "))
    assert response.json() == {"status": "empty"}


def test_mail_for_agency_b_never_lands_in_agency_a(client, owner, llm):
    other = signup(client, agency_name="Other Agency")
    job = parsed_job()
    answer_with(llm, job)
    post_email(client, email_fields(intake_address(client, other), forwarded(job)))
    assert client.get(f"{API}/jobs", headers=owner.headers).json()["items"] == []
    assert len(client.get(f"{API}/jobs", headers=other.headers).json()["items"]) == 1
