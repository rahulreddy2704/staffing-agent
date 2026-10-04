"""What the C6 audit asked for: no way out without approval (H1), the candidate and job are
checked again when it goes out (M1), no contact or personal details reach the client (M2), and
the client never reads the pre-screen's red flags (M3)."""

import json
import uuid
from types import SimpleNamespace

import pytest

from app.modules.candidates import extract
from app.modules.preparation.tailoring import JobFocus
from app.modules.submissions import sending
from app.modules.submissions.emails import Sender
from app.modules.submittals import client_email, screening, writeup
from app.modules.submittals.content import strip_contact_text
from tests.modules.preparation.helpers import RESUME, SKILLS
from tests.modules.submissions.helpers import connect_mailbox
from tests.modules.submissions.test_extension import _ext, _token
from tests.modules.submittals.helpers import (
    call,
    candidate,
    client_company,
    client_job,
    make,
)
from tests.support import API, execute_as_owner, invite_and_accept

# The audit's leaks, as resumes write them.
LEAKY_RESUME = (
    RESUME.replace(
        "Dallas, TX\n",
        "Dallas TX 75201-1234 469-555-0142\n",
        1,
    )
    .replace(
        "PROFESSIONAL SUMMARY\n",
        "PROFESSIONAL SUMMARY\n• Built JavaScript dashboards for operations.\n"
        "• Portfolio: ravikumar.dev | twitter.com/ravik | medium.com/@ravik\n",
        1,
    )
    .replace(
        "• Automated builds and deployments with Jenkins pipelines.\n",
        "• Automated builds and deployments with Jenkins pipelines.\n"
        "Personal Information\nAddress: 12 Elm St, Dallas, TX 75201\n"
        "Date of birth: 01/02/1990 | Nationality: Indian | Marital Status: Single\n"
        "Declaration\nI hereby declare that the above information is true.\n",
        1,
    )
)
LEAKS = (
    "75201",
    "469-555-0142",
    "ravikumar.dev",
    "twitter.com",
    "medium.com",
    "@ravik",
    "12 Elm St",
    "01/02/1990",
    "Indian",
    "Marital",
    "hereby declare",
)


def _pending(client, owner, **candidate_options):
    company = client_company(client, owner)
    job = client_job(client, owner, company["id"])
    return make(client, owner, job["id"], candidate(owner, **candidate_options))


def test_the_extension_and_portal_cant_send_an_unapproved_submittal(client, owner):
    pack = _pending(client, owner)
    token = _token(client, owner)

    extension = client.post(
        f"{API}/extension/submissions/{pack['id']}/applied", headers=_ext(token)
    )
    portal = client.post(f"{API}/submissions/{pack['id']}/applied", json={}, headers=owner.headers)

    for response in (extension, portal):
        assert response.status_code == 400 and "needs approval" in response.json()["detail"]
    after = call(client, owner, "GET", f"/{pack['id']}")
    assert after["status"] == "pending_approval" and after["sent_at"] is None


def test_approving_checks_the_candidate_and_job_again(client, owner, admin_engine):
    pack = _pending(client, owner)
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET status = 'do_not_use' WHERE id = :id",
        id=pack["candidate"]["id"],
    )
    refused = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        400,
        delivery="download",
        version=pack["version"],
    )
    assert "do not use" in refused["detail"]

    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET status = 'active' WHERE id = :id",
        id=pack["candidate"]["id"],
    )
    execute_as_owner(
        admin_engine, "UPDATE job_orders SET status = 'closed' WHERE id = :id", id=pack["job"]["id"]
    )
    refused = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        400,
        delivery="download",
        version=pack["version"],
    )
    assert "active requirement" in refused["detail"]
    assert call(client, owner, "GET", f"/{pack['id']}")["approved_at"] is None


def test_the_send_task_checks_again_before_the_email_goes(
    client, owner, smtp, admin_engine, monkeypatch
):
    connect_mailbox(client, owner)
    pack = _pending(client, owner)
    monkeypatch.setattr(sending, "_enqueue", lambda db, agency_id, email_id: None)
    queued = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        delivery="email",
        version=pack["version"],
        to="priya@contoso.example",
        subject="Submittal",
        body="Hi Priya",
    )
    assert queued["email"]["status"] == "queued"
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET status = 'do_not_use' WHERE id = :id",
        id=pack["candidate"]["id"],
    )

    sending.send_queued_email(uuid.UUID(owner.agency_id), uuid.UUID(queued["email"]["id"]))

    after = call(client, owner, "GET", f"/{pack['id']}")
    assert smtp.sent == [] and after["email"]["status"] == "failed"
    assert "do not use" in after["email"]["error"] and after["status"] == "pending_approval"


def test_contact_and_personal_details_never_reach_the_client(client, owner, smtp):
    assert strip_contact_text("Dallas TX 75201-1234 469-555-0142") == "Dallas TX"
    assert strip_contact_text("Built ASP.NET and Node.js apps, 2019 - 2021") == (
        "Built ASP.NET and Node.js apps, 2019 - 2021"
    )
    connect_mailbox(client, owner)
    pack = _pending(
        client, owner, resume_text=LEAKY_RESUME, skills=[s for s in SKILLS if s != "Java"]
    )
    draft = pack["email_draft"]

    table = {row["skill"]: row for row in pack["writeup"]["skills"]}
    assert table["Java"]["evidence"] == (
        "8 years of experience building Java services for banking clients."
    )
    texts = [json.dumps(pack["writeup"]), draft["body"]]
    for fmt in ("pdf", "docx"):
        response = client.get(
            f"{API}/submittals/{pack['id']}/resume?format={fmt}", headers=owner.headers
        )
        texts.append(extract.extract_text(response.content, fmt))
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
    assert sent["client_status"] == "sent"
    texts.append(extract.extract_text(smtp.sent[0][1].attachments[0].data, "pdf"))

    for text in texts:
        for leak in LEAKS:
            assert leak not in text, (leak, text[:300])
    assert "First Harbor Bank" in texts[2] and "Built JavaScript dashboards" in texts[2]


def _screen(**answers):
    questions = [
        {"key": f"skill_{n}", "kind": "skill", "skill": skill}
        for n, skill in enumerate(("Java", "Kafka", "Terraform"))
    ]
    values = {key: {"text": "", "value": value} for key, value in answers.items()}
    for n, rating in enumerate((3, 1, 0)):
        values[f"skill_{n}"] = {"text": "", "value": None, "rating": rating}
    return SimpleNamespace(questions=questions, answers=values)


def test_the_client_reads_only_positive_screen_facts():
    risky = _screen(
        interest=True,
        availability=2,
        rate={"amount": 95, "unit": "hour"},
        work_auth=True,
        sponsorship=True,
        location=False,
    )

    highlights = screening.client_highlights(risky)

    assert highlights == (
        "Interested; can start in about 2 weeks.",
        "Authorized to work in the US.",
        "Skills: solid on Java.",
    )
    flags = ("Will need visa sponsorship.", "No hands-on Terraform experience.")
    facts = writeup.Facts(
        base=SimpleNamespace(),  # not read by writeup.screening()
        focus=JobFocus("Java Developer", ("Java",), (), ""),
        screening=writeup.Screening(88, highlights, flags, None),
    )
    content = {"fit": [], "skills": [], "screening": writeup.screening(facts)}
    assert content["screening"]["red_flags"] == list(flags)  # the approver still sees them
    body = client_email.draft(
        SimpleNamespace(full_name="Ravi Kumar"),
        SimpleNamespace(title="Java Developer"),
        content,
        Sender("Riley", "riley@acme.example", "Acme Staffing"),
        [{"name": "Priya Shah", "email": "priya@contoso.example"}],
    ).body
    assert "Pre-screen: 88/100" in body and "solid on Java" in body
    for internal in ("sponsorship", "thin on", "no hands-on", "Terraform", "Kafka", "$95"):
        assert internal not in body, internal


def test_the_same_client_is_found_by_its_record_not_its_spelling(client, owner, admin_engine):
    """M4: two job orders of one client, the end client written two ways or as a placeholder."""
    company = client_company(client, owner)
    jobs = [client_job(client, owner, company["id"], title=f"Java Developer {n}") for n in "123"]
    for job, written in zip(jobs, ("Contoso", "Contoso Health Inc", "Confidential"), strict=True):
        execute_as_owner(
            admin_engine,
            "UPDATE job_orders SET end_client = :e WHERE id = :id",
            e=written,
            id=job["id"],
        )
    candidate_id = candidate(owner)
    pack = make(client, owner, jobs[0]["id"], candidate_id)
    call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        delivery="download",
        version=pack["version"],
    )

    for job in jobs[1:]:
        refused = make(client, owner, job["id"], candidate_id, expect=409)
        assert "within the agency's 30-day window" in refused["detail"]
    placeholder = make(client, owner, jobs[2]["id"], candidate(owner))
    assert placeholder["end_client"] == "Contoso Health"


def test_a_resume_that_cant_be_rendered_never_leaves_the_email_queued(
    client, owner, smtp, monkeypatch
):
    """L1: rendered at approval; a failure in the send task fails the email, so it can be
    sent again."""
    connect_mailbox(client, owner)
    pack = _pending(client, owner)
    monkeypatch.setattr(sending, "_enqueue", lambda db, agency_id, email_id: None)
    body = {"delivery": "email", "to": "priya@contoso.example", "subject": "S", "body": "Hi"}
    queued = call(client, owner, "POST", f"/{pack['id']}/approve", version=pack["version"], **body)

    def broken(*args, **kwargs):
        raise RuntimeError("font missing")

    monkeypatch.setattr("app.modules.submittals.export.render_pdf", broken)
    sending.send_queued_email(uuid.UUID(owner.agency_id), uuid.UUID(queued["email"]["id"]))

    after = call(client, owner, "GET", f"/{pack['id']}")
    assert after["email"]["status"] == "failed" and smtp.sent == []
    assert after["email"]["error"] == sending.ATTACHMENT_FAILED
    with pytest.raises(RuntimeError):
        client.post(
            f"{API}/submittals/{pack['id']}/approve",
            json={"version": after["version"], **body},
            headers=owner.headers,
        )
    assert call(client, owner, "GET", f"/{pack['id']}")["email"]["status"] == "failed"


def test_a_remake_keeps_the_approvers_edits_and_the_submitted_rate(client, owner, admin_engine):
    """L2."""
    pack = _pending(client, owner)
    line = "Streamed account events to Kafka topics for reporting."
    edited = call(
        client,
        owner,
        "PATCH",
        f"/{pack['id']}",
        fit=[*(item["text"] for item in pack["writeup"]["fit"]), line],
        availability="Two weeks",
    )

    remade = make(client, owner, pack["job"]["id"], pack["candidate"]["id"], remake=True)

    assert [item["text"] for item in remade["writeup"]["fit"]] == [
        item["text"] for item in edited["writeup"]["fit"]
    ]
    assert remade["writeup"]["availability"] == {"text": "Two weeks", "source": "recruiter"}
    assert remade["approved_at"] is None


def test_approval_is_bound_to_what_was_reviewed_and_withdrawing_needs_an_approver(client, owner):
    """L3."""
    pack = _pending(client, owner)
    call(client, owner, "PATCH", f"/{pack['id']}", availability="Two weeks")

    stale = call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        409,
        delivery="download",
        version=pack["version"],
    )
    assert "changed since you opened it" in stale["detail"]

    recruiter = invite_and_accept(client, owner)
    withdrawn = client.post(
        f"{API}/submissions/{pack['id']}/withdraw", json={"reason": "No"}, headers=recruiter.headers
    )
    assert withdrawn.status_code == 403
    assert call(client, owner, "GET", f"/{pack['id']}")["status"] == "pending_approval"


def test_free_text_facts_are_stripped_of_contact_details(client, owner, admin_engine):
    """L4: the profile's availability, and the approver's own rate and work authorization."""
    company = client_company(client, owner)
    job = client_job(client, owner, company["id"])
    candidate_id = candidate(owner)
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET availability = :a WHERE id = :id",
        a="2 weeks, call 469-555-0142 or ravi@mail.example",
        id=candidate_id,
    )
    pack = make(client, owner, job["id"], candidate_id)
    assert pack["writeup"]["availability"]["text"] == "2 weeks, call or"

    edited = call(
        client,
        owner,
        "PATCH",
        f"/{pack['id']}",
        rate="$90/hr, text (469) 555-0142",
        work_auth="H1B, see ravikumar.dev",
    )

    assert edited["writeup"]["rate"]["text"] == "$90/hr, text"
    assert edited["writeup"]["work_auth"]["text"] == "H1B, see"
    for leak in ("555-0142", "ravi@", "ravikumar.dev"):
        assert leak not in edited["email_draft"]["body"]
