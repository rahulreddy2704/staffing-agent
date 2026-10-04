"""Making a submittal pack: one click, under 30 seconds, client-ready, nothing invented."""

import time

from app.modules.candidates import extract
from tests.fakes import FakeLLM
from tests.modules.submittals.helpers import (
    CONTACT_EMAIL,
    CONTACT_PHONE,
    candidate,
    client_company,
    client_job,
    fit_answer,
    make,
)
from tests.support import API, actions, execute_as_owner, invite_and_accept

HONEST = (
    "Developed payment microservices in Java and Spring Boot handling 2 million transactions a day."
)


def _setup(client, owner):
    company = client_company(client, owner)
    job = client_job(client, owner, company["id"])
    return company, job, candidate(owner)


def test_one_click_builds_a_client_ready_pack_in_under_30_seconds(
    client, owner, llm: FakeLLM, admin_engine
):
    company, job, candidate_id = _setup(client, owner)
    fit_answer(
        llm,
        (HONEST, ["r0b0"]),
        ("8 years of experience building Java services for banking clients.", ["s0"]),
        ("Expert in Terraform with 12 years at Google.", ["skills"]),
    )

    started = time.perf_counter()
    pack = make(client, owner, job["id"], candidate_id, rate_submitted="95")
    elapsed = time.perf_counter() - started

    assert elapsed < 30 and 0 <= pack["generation_ms"] < 30_000
    assert pack["status"] == "pending_approval" == pack["client_status"]
    assert pack["client"] == {"id": company["id"], "name": "Contoso Health"}
    assert pack["mode"] == "ai" and pack["resume_source"] == "base"
    writeup = pack["writeup"]
    assert [line["text"] for line in writeup["fit"]] == [
        HONEST,
        "8 years of experience building Java services for banking clients.",
    ]
    assert [b["text"] for b in pack["blocked"]] == ["Expert in Terraform with 12 years at Google."]
    table = {row["skill"]: row for row in writeup["skills"]}
    assert table["Java"]["found"] and table["Java"]["evidence"] == "Listed in skills"
    assert table["Terraform"] == {
        "skill": "Terraform",
        "kind": "nice",
        "found": False,
        "evidence": None,
    }
    assert writeup["rate"] == {"text": "$95/hr", "source": "submission"}
    assert writeup["work_auth"] == {"text": "H1B", "source": "profile"}
    assert writeup["availability"] is None and writeup["screening"] is None
    assert pack["email_draft"]["to"] == "priya@contoso.example"
    assert pack["email_draft"]["subject"] == "Submittal: Ravi Kumar for Senior Java Developer"
    assert (
        "Hi Priya," in pack["email_draft"]["body"] and "Rate: $95/hr" in pack["email_draft"]["body"]
    )
    assert "submittal.created" in actions(admin_engine, owner.agency_id)

    # The model never saw who the candidate is or how to reach them.
    (seen,) = [c["text"] for c in llm.calls if "<resume>" in c["text"]]
    assert "Ravi" not in seen and CONTACT_EMAIL not in seen and "555-0142" not in seen

    for fmt, kind in (("pdf", "pdf"), ("docx", "docx")):
        response = client.get(
            f"{API}/submittals/{pack['id']}/resume?format={fmt}", headers=owner.headers
        )
        assert response.status_code == 200, response.text
        text = extract.extract_text(response.content, kind)
        assert "Ravi Kumar" in text and "First Harbor Bank" in text
        assert CONTACT_EMAIL not in text and CONTACT_PHONE not in text
        assert "linkedin" not in text.lower() and "555-0142" not in text


def test_without_an_api_key_the_fit_lines_come_from_the_data(client, owner):
    _, job, candidate_id = _setup(client, owner)

    pack = make(client, owner, job["id"], candidate_id)

    assert pack["mode"] == "rules" and "no API key" in pack["warning"]
    assert [line["text"] for line in pack["writeup"]["fit"]] == [
        "Shows 3 of 3 must-have skills: Java, Spring Boot, Kafka.",
        "8 years of total experience.",
        "Most recent role: Java Developer at First Harbor Bank.",
    ]
    assert pack["writeup"]["rate"] is None
    assert "Rate:" not in pack["email_draft"]["body"]


def test_making_it_again_opens_the_waiting_one_and_remake_rebuilds_it(client, owner, admin_engine):
    _, job, candidate_id = _setup(client, owner)
    first = make(client, owner, job["id"], candidate_id, rate_submitted="95")

    again = make(client, owner, job["id"], candidate_id, expect=200)
    remade = make(client, owner, job["id"], candidate_id, remake=True, rate_submitted="90")

    assert again["id"] == first["id"] and again["version"] == first["version"]
    assert again["writeup"]["rate"]["text"] == "$95/hr"
    assert remade["id"] == first["id"] and remade["writeup"]["rate"]["text"] == "$90/hr"
    assert "submittal.regenerated" in actions(admin_engine, owner.agency_id)


def test_the_same_candidate_cant_go_to_the_same_client_within_the_window(
    client, owner, admin_engine
):
    company, job, candidate_id = _setup(client, owner)
    pack = make(client, owner, job["id"], candidate_id)
    sent = client.post(
        f"{API}/submittals/{pack['id']}/approve",
        json={"delivery": "download", "version": pack["version"]},
        headers=owner.headers,
    )
    assert sent.status_code == 200, sent.text
    other = client_job(client, owner, company["id"], title="Java Engineer")

    refused = make(client, owner, other["id"], candidate_id, expect=409)
    assert "within the agency's 30-day window" in refused["detail"]

    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET applied_at = now() - interval '31 days' WHERE id = :id",
        id=pack["id"],
    )
    assert make(client, owner, other["id"], candidate_id)["status"] == "pending_approval"


def test_the_window_is_an_agency_setting_for_owners_and_admins(client, owner, admin_engine):
    recruiter = invite_and_accept(client, owner)
    url = f"{API}/submittals/settings"
    assert client.get(url, headers=recruiter.headers).json() == {"duplicate_window_days": 30}
    denied = client.patch(url, json={"duplicate_window_days": 7}, headers=recruiter.headers)
    assert denied.status_code == 403
    assert (
        client.patch(url, json={"duplicate_window_days": 0}, headers=owner.headers).status_code
        == 422
    )

    changed = client.patch(url, json={"duplicate_window_days": 7}, headers=owner.headers)

    assert changed.json() == {"duplicate_window_days": 7}
    _, job, candidate_id = _setup(client, owner)
    assert make(client, owner, job["id"], candidate_id)["duplicate_window_days"] == 7
    assert "agency.submittal_settings_updated" in actions(admin_engine, owner.agency_id)


def test_only_client_job_orders_get_submittals(client, owner, admin_engine):
    _, job, candidate_id = _setup(client, owner)
    execute_as_owner(
        admin_engine,
        "UPDATE job_orders SET kind = 'external_requirement', apply_method = 'email'"
        " WHERE id = :id",
        id=job["id"],
    )

    refused = make(client, owner, job["id"], candidate_id, expect=400)

    assert "Use Apply for a requirement" in refused["detail"]


def test_a_candidate_without_a_resume_is_refused(client, owner):
    company = client_company(client, owner)
    job = client_job(client, owner, company["id"])
    candidate_id = candidate(owner, resume_text=None, work_history=None)

    refused = make(client, owner, job["id"], candidate_id, expect=400)

    assert "no parsed resume" in refused["detail"]
