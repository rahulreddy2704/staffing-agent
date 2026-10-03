"""The prepare panel through the API: open, tailor, edit, approve, download."""

import io
import uuid

from docx import Document
from pypdf import PdfReader

from app.core.tenancy import tenant_session
from app.modules.preparation.tailoring import BulletRewrite, SummarySentence, TailorOutput
from tests.modules.preparation.helpers import (
    add_consultant,
    answer,
    confirm_rtr,
    get_panel,
    java_requirement,
    open_panel,
    pair,
    tailor_calls,
)
from tests.support import API, actions, activity_rows, invite_and_accept, signup

REWRITE = TailorOutput(
    summary=[
        SummarySentence(
            text="Java developer with 8 years building services for banking clients.",
            source_ids=["s0", "title"],
        ),
        SummarySentence(text="Streams account events through Kafka.", source_ids=["r0b2"]),
    ],
    bullets=[
        BulletRewrite(id="r0b2", text="Streamed account events to Kafka topics for reporting."),
        BulletRewrite(id="r1b1", text="Automated builds and deployments on AWS with Jenkins."),
    ],
)


def _tailored(client, account, tailored_id):
    response = client.get(f"{API}/tailored-resumes/{tailored_id}", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_opening_the_panel_verifies_and_tailors(client, llm, admin_engine):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    answer(llm, REWRITE)

    panel = open_panel(client, account, job["id"], candidate_id)

    tailored = panel["tailored_resume"]
    assert tailored["status"] == "draft"  # the Celery task ran (eager in tests)
    assert tailored["mode"] == "ai"
    assert tailored["prompt_id"] == "resume_tailor@v1"
    summary = [item["text"] for item in tailored["content"]["summary"]]
    assert summary[0].startswith("Java developer with 8 years")
    # The AWS rewrite was blocked and its bullet kept its words.
    assert [(b["where"], b["reason"]) for b in tailored["blocked"]] == [
        ("r1b1", 'Adds "AWS", which isn\'t in the resume.')
    ]
    diff = tailored["diff"]
    assert diff["counts"]["reworded"] == 1
    assert diff["skills"]["after"][:3] == ["Java", "Spring Boot", "Kafka"]
    assert panel["verification"]["checks"][0]["name"] == "visa"
    assert panel["readiness"]["status"] == "failed"  # RTR isn't confirmed yet
    assert panel["base_resume"]["version"] == 1
    assert {
        "verification.recorded",
        "tailored_resume.requested",
        "tailored_resume.generated",
    } <= set(actions(admin_engine, account.agency_id))
    generated = next(
        row
        for row in activity_rows(admin_engine, account.agency_id)
        if row["action"] == "tailored_resume.generated"
    )
    assert generated["actor_type"] == "ai"
    assert generated["metadata"]["blocked"] == 1


def test_opening_again_does_not_tailor_again(client, llm):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    answer(llm, REWRITE)
    first = open_panel(client, account, job["id"], candidate_id)
    second = open_panel(client, account, job["id"], candidate_id)
    assert first["tailored_resume"]["id"] == second["tailored_resume"]["id"]
    assert len(tailor_calls(llm)) == 1
    assert (
        get_panel(client, account, job["id"], candidate_id)["tailored_resume"]["id"]
        == (first["tailored_resume"]["id"])
    )


def test_without_a_key_the_panel_gets_a_rules_tailoring(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    tailored = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    assert (tailored["status"], tailored["mode"]) == ("draft", "rules")
    assert "no API key" in tailored["warning"]


def test_a_consultant_without_a_resume_gets_checks_but_no_tailoring(client):
    account = signup(client)
    candidate_id = add_consultant(account, resume_text=None, work_history=None)
    job = java_requirement(client, account)
    panel = open_panel(client, account, job["id"], candidate_id)
    assert panel["tailored_resume"] is None
    assert panel["base_resume"] is None
    fresh = next(c for c in panel["verification"]["checks"] if c["name"] == "resume_fresh")
    assert (fresh["status"], fresh["detail"]) == ("failed", "No parsed resume on file")
    response = client.post(f"{pair(job['id'], candidate_id)}/tailored-resumes",
                           headers=account.headers)  # fmt: skip
    assert response.status_code == 409


def test_tailor_again_makes_a_new_draft(client, llm, admin_engine):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    first = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    answer(llm, REWRITE)
    response = client.post(f"{pair(job['id'], candidate_id)}/tailored-resumes",
                           headers=account.headers)  # fmt: skip
    assert response.status_code == 202, response.text
    second = get_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    assert second["id"] != first["id"]
    assert second["mode"] == "ai"


def test_recruiter_edits_that_trace_are_saved_and_logged(client, admin_engine):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    tailored = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    response = client.patch(
        f"{API}/tailored-resumes/{tailored['id']}",
        json={
            "summary": "Java developer with 8 years of experience. "
                       "Built REST APIs with Spring Boot and PostgreSQL.",
            "skills": ["Kafka", "java", "Spring Boot"],
            "bullets": [{"id": "r0b0", "text": "Built payment microservices in Java and Spring "
                                              "Boot handling 2 million transactions a day."}],
            "hidden": ["r0b1"],
        },
        headers=account.headers,
    )  # fmt: skip
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"]["skills"] == ["Kafka", "Java", "Spring Boot"]
    assert body["content"]["hidden"] == ["r0b1"]
    assert [item["origin"] for item in body["content"]["summary"]] == ["recruiter", "base"]
    assert body["diff"]["skills"]["left_out"] == ["PostgreSQL", "Docker", "Jenkins"]
    assert body["diff"]["counts"] == {"reworded": 1, "moved_up": 1, "hidden": 1}
    assert body["edited_at"] is not None
    assert "tailored_resume.edited" in actions(admin_engine, account.agency_id)


def test_edits_that_add_anything_are_refused_and_nothing_changes(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    tailored = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    for body, reason in [
        ({"skills": ["Java", "Terraform"]}, '"Terraform" isn\'t in the resume\'s skills'),
        ({"summary": "Java developer with 12 years at Goldman Sachs."}, '"12"'),
        ({"summary": "AWS certified Java developer."}, '"AWS"'),
        ({"bullets": [{"id": "r1b0", "text": "Maintained billing tools in Java and Kafka."}]},
         '"Kafka"'),
        ({"bullets": [{"id": "r9b9", "text": "Anything."}]}, "no bullet r9b9"),
        ({"hidden": ["r0b7"]}, "nothing to hide called r0b7"),
    ]:  # fmt: skip
        response = client.patch(
            f"{API}/tailored-resumes/{tailored['id']}", json=body, headers=account.headers
        )
        assert response.status_code == 400, body
        assert reason in response.json()["detail"], response.json()["detail"]
    assert _tailored(client, account, tailored["id"])["content"] == tailored["content"]


def test_approving_freezes_the_resume_and_names_the_approver(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    candidate_id = add_consultant(owner)
    job = java_requirement(client, owner)
    tailored = open_panel(client, owner, job["id"], candidate_id)["tailored_resume"]
    response = client.post(
        f"{API}/tailored-resumes/{tailored['id']}/approve", headers=recruiter.headers
    )
    assert response.status_code == 200, response.text
    approved = response.json()
    assert approved["status"] == "approved"
    assert approved["approved_by"]["name"] == "Riley Recruiter"
    panel = get_panel(client, owner, job["id"], candidate_id)
    assert panel["readiness"]["tailored_resume_id"] == tailored["id"]
    response = client.patch(
        f"{API}/tailored-resumes/{tailored['id']}", json={"hidden": []}, headers=owner.headers
    )
    assert response.status_code == 409
    assert "tailored_resume.approved" in actions(admin_engine, owner.agency_id)


def test_only_the_newest_tailoring_can_be_approved(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    old = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    client.post(f"{pair(job['id'], candidate_id)}/tailored-resumes", headers=account.headers)
    response = client.post(f"{API}/tailored-resumes/{old['id']}/approve", headers=account.headers)
    assert response.status_code == 409


def test_downloads_render_the_tailored_content_without_contact_details(client, llm):
    account = signup(client, agency_name="Bench Pros")
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    answer(llm, REWRITE)
    tailored = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    client.patch(f"{API}/tailored-resumes/{tailored['id']}", json={"hidden": ["r0b1"]},
                 headers=account.headers)  # fmt: skip
    client.post(f"{API}/tailored-resumes/{tailored['id']}/approve", headers=account.headers)

    docx = client.get(f"{API}/tailored-resumes/{tailored['id']}/download?format=docx",
                      headers=account.headers)  # fmt: skip
    assert docx.status_code == 200, docx.text
    assert (
        "Ravi%20Kumar%20-%20Senior%20Java%20Developer.docx" in docx.headers["content-disposition"]
    )
    document = Document(io.BytesIO(docx.content))
    text = "\n".join(p.text for p in document.paragraphs)
    assert "Java developer with 8 years building services for banking clients." in text
    assert "Streamed account events to Kafka topics for reporting." in text
    assert "Wrote unit tests with JUnit" not in text  # hidden
    assert "Java Developer — First Harbor Bank" in text
    assert "Jan 2021 – Present" in text
    assert "@example.com" not in text and "+1512" not in text
    footer = document.sections[0].footer.paragraphs[0].text
    assert footer.startswith("Presented by Olivia Owner") and footer.endswith("Bench Pros")

    pdf = client.get(f"{API}/tailored-resumes/{tailored['id']}/download?format=pdf",
                     headers=account.headers)  # fmt: skip
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    pdf_text = " ".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "Streamed account events to Kafka topics for reporting." in " ".join(pdf_text.split())
    assert "Bench Pros" in pdf_text


def test_approved_only_rendering_refuses_a_draft(client):
    from app.core.errors import ConflictError
    from app.modules.preparation.export import render_tailored_resume

    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    tailored = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        try:
            render_tailored_resume(db, uuid.UUID(tailored["id"]), "docx")
        except ConflictError as exc:
            assert "isn't approved" in exc.message
        else:
            raise AssertionError("a draft was rendered as approved")


def test_apply_sends_the_approved_tailored_resume(client):
    """BS4 and BS5 together: the panel's approved resume is the file the submission carries."""
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    tailored_id = open_panel(client, account, job["id"], candidate_id)["tailored_resume"]["id"]
    approve = client.post(f"{API}/tailored-resumes/{tailored_id}/approve", headers=account.headers)
    assert approve.status_code == 200, approve.text
    confirm_rtr(client, account, job["id"], candidate_id)
    client.post(f"{pair(job['id'], candidate_id)}/verifications", headers=account.headers)

    applied = client.post(
        f"{pair(job['id'], candidate_id)}/apply",
        json={"rtr_confirmed": True},
        headers=account.headers,
    )

    assert applied.status_code == 200, applied.text
    body = applied.json()
    assert body["readiness"]["status"] == "passed"
    assert body["resume"]["kind"] == "tailored"
    assert body["submission"]["tailored_resume_id"] == tailored_id
    file = client.get(body["resume"]["download_url"], headers=account.headers)
    assert file.status_code == 200, file.text
    assert file.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml"
    )
    assert Document(io.BytesIO(file.content)).paragraphs
