"""Job orders through the API: paste and manual intake, review, edit, activate. Tasks run inline."""

import pytest

from app.ai.llm import LLMRefusalError
from tests.modules.jobs.helpers import answer_with, get_job, job_text, parsed_job, paste
from tests.support import API, actions, invite_and_accept, signup


@pytest.fixture
def owner(client):
    return signup(client)


def create_client(client, account, name="Contoso Health"):
    response = client.post(f"{API}/clients", json={"name": name}, headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()


def patch(client, account, job_id, body):
    return client.patch(f"{API}/jobs/{job_id}", json=body, headers=account.headers)


def test_a_pasted_job_order_becomes_a_structured_draft(client, owner, llm, admin_engine):
    """Done-when: a pasted JD becomes a structured job (the parse runs as a task)."""
    contoso = create_client(client, owner, "Contoso Health, Inc.")
    job = parsed_job()
    answer_with(llm, job)
    created = paste(client, owner, job_text(job))
    assert created["source"] == "paste" and created["status"] == "draft"

    detail = get_job(client, owner, created["id"])
    assert detail["parse_status"] == "parsed"
    assert detail["title"] == "Senior Java Developer"
    assert detail["must_have_skills"] == ["Java", "Spring Boot", "PostgreSQL"]
    assert detail["nice_to_have_skills"] == ["Kafka"]
    assert (detail["city"], detail["state"], detail["remote_type"]) == ("Dallas", "TX", "hybrid")
    assert (detail["bill_rate"], detail["pay_rate_max"], detail["rate_unit"]) == (
        "95.00",
        "70.00",
        "hour",
    )
    assert detail["work_auth_allowed"] == ["green_card", "us_citizen"]
    assert (detail["openings"], detail["c2c_allowed"], detail["min_years_experience"]) == (
        2,
        False,
        "7.0",
    )
    # "Contoso Health" matched the existing "Contoso Health, Inc.".
    assert detail["client"] == {"id": contoso["id"], "name": "Contoso Health, Inc."}
    assert detail["owner"]["id"] == owner.user_id
    assert detail["activation_problems"] == []
    assert {"job.created", "job.parsed"} <= set(actions(admin_engine, owner.agency_id))


def test_an_unknown_client_is_suggested_not_created(client, owner, llm):
    job = parsed_job(client_name="Initech")
    answer_with(llm, job)
    detail = get_job(
        client,
        owner,
        paste(client, owner, job_text(job).replace("Contoso Health", "Initech"))["id"],
    )
    assert detail["client"] is None
    assert detail["suggested_client_name"] == "Initech"


def test_a_failed_parse_shows_why_and_can_be_retried(client, owner, llm):
    llm.handler = lambda text: LLMRefusalError("other", None)
    job = parsed_job()
    created = paste(client, owner, job_text(job))
    failed = get_job(client, owner, created["id"])
    assert failed["parse_status"] == "failed"
    assert failed["parse_error"] == "The AI couldn't parse this job order. Try again."
    assert "Add a job title." in failed["activation_problems"]

    answer_with(llm, job)
    response = client.post(f"{API}/jobs/{created['id']}/reparse", headers=owner.headers)
    assert response.status_code == 200
    assert get_job(client, owner, created["id"])["parse_status"] == "parsed"


def test_a_recruiters_edits_survive_a_reparse(client, owner, llm):
    job = parsed_job()
    answer_with(llm, job)
    job_id = paste(client, owner, job_text(job))["id"]
    response = patch(
        client, owner, job_id, {"must_have_skills": ["Java", "AWS"], "priority": "urgent"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["edited_fields"] == ["must_have_skills"]

    client.post(f"{API}/jobs/{job_id}/reparse", headers=owner.headers)
    detail = get_job(client, owner, job_id)
    assert detail["must_have_skills"] == ["Java", "AWS"]
    assert detail["nice_to_have_skills"] == ["Kafka"]  # not edited, so the parse still sets it
    assert detail["priority"] == "urgent"


def test_a_job_can_be_typed_in_by_hand(client, owner, llm):
    contoso = create_client(client, owner)
    response = client.post(
        f"{API}/jobs",
        json={
            "title": "Forklift Operator",
            "client_id": contoso["id"],
            "must_have_skills": ["Forklift certification", "forklift certification", "OSHA 10"],
            "remote_type": "onsite",
            "city": "Phoenix",
            "state": "arizona",
            "openings": 5,
            "pay_rate_max": "22.50",
            "rate_unit": "hour",
            "work_auth_allowed": ["us_citizen", "green_card"],
        },
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["source"], body["parse_status"], body["state"]) == ("manual", None, "AZ")
    assert body["must_have_skills"] == ["Forklift certification", "OSHA 10"]
    assert "must_have_skills" in body["edited_fields"]
    assert llm.calls == []


@pytest.mark.parametrize(
    "body,message",
    [
        ({"title": "X", "bill_rate": "90"}, "per hour or per year"),
        (
            {"title": "X", "pay_rate_min": "90", "pay_rate_max": "50", "rate_unit": "hour"},
            "above the maximum",
        ),
        (
            {"title": "X", "client_id": "00000000-0000-0000-0000-000000000000"},
            "client doesn't exist",
        ),
        (
            {"title": "X", "owner_user_id": "00000000-0000-0000-0000-000000000000"},
            "active team member",
        ),
    ],
)
def test_inconsistent_jobs_are_refused(client, owner, body, message):
    response = client.post(f"{API}/jobs", json=body, headers=owner.headers)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_activation_checks_the_job_is_complete(client, owner, admin_engine):
    job_id = client.post(
        f"{API}/jobs", json={"title": "QA Engineer"}, headers=owner.headers
    ).json()["id"]
    response = client.post(f"{API}/jobs/{job_id}/activate", headers=owner.headers)
    assert response.status_code == 400
    assert "must-have skill" in response.json()["detail"]
    assert "onsite, hybrid or remote" in response.json()["detail"]

    patch(client, owner, job_id, {"must_have_skills": ["Selenium"], "remote_type": "remote"})
    activated = client.post(f"{API}/jobs/{job_id}/activate", headers=owner.headers)
    assert activated.status_code == 200, activated.text
    assert activated.json()["status"] == "active" and activated.json()["activated_at"]
    assert client.post(f"{API}/jobs/{job_id}/activate", headers=owner.headers).status_code == 409
    assert "job.activated" in actions(admin_engine, owner.agency_id)


def test_status_changes_follow_the_workflow(client, owner):
    job_id = client.post(
        f"{API}/jobs",
        json={
            "title": "RN",
            "must_have_skills": ["BLS"],
            "remote_type": "onsite",
            "city": "Austin",
        },
        headers=owner.headers,
    ).json()["id"]
    assert patch(client, owner, job_id, {"status": "active"}).status_code == 400  # use activate
    client.post(f"{API}/jobs/{job_id}/activate", headers=owner.headers)
    assert patch(client, owner, job_id, {"status": "on_hold"}).json()["status"] == "on_hold"
    assert patch(client, owner, job_id, {"status": "active"}).json()["status"] == "active"
    filled = patch(client, owner, job_id, {"status": "filled"}).json()
    assert filled["status"] == "filled" and filled["closed_at"]
    assert patch(client, owner, job_id, {"status": "active"}).status_code == 409

    items = client.get(f"{API}/jobs/{job_id}/activity", headers=owner.headers).json()["items"]
    changes = [
        (i["metadata"]["from"], i["metadata"]["to"])
        for i in items
        if i["action"] == "job.status_changed"
    ]
    assert changes == [("active", "filled"), ("on_hold", "active"), ("active", "on_hold")]


def test_the_job_list_filters_and_sorts(client, owner, llm):
    recruiter = invite_and_accept(client, owner)
    contoso = create_client(client, owner)
    java = parsed_job()
    nurse = parsed_job(
        "ICU Registered Nurse",
        client_name=None,
        must_have_skills=["BLS", "ACLS"],
        nice_to_have_skills=[],
        work_authorization_allowed=[],
        work_authorization_statement=None,
    )
    answer_with(llm, java, nurse)
    paste(client, owner, job_text(java), client_id=contoso["id"])
    paste(
        client,
        recruiter,
        job_text(nurse).replace("Contoso Health", "Confidential"),
        priority="urgent",
    )
    client.post(
        f"{API}/jobs", json={"title": "Night Shift Forklift Operator"}, headers=owner.headers
    )

    def titles(**params):
        response = client.get(f"{API}/jobs", params=params, headers=owner.headers)
        assert response.status_code == 200, response.text
        return [job["title"] for job in response.json()["items"]]

    assert titles(q="nurse") == ["ICU Registered Nurse"]
    assert titles(q="spring boot") == ["Senior Java Developer"]
    assert titles(q="contoso") == ["Senior Java Developer"]  # by client name
    assert titles(client_id=contoso["id"]) == ["Senior Java Developer"]
    assert titles(owner="me", sort="received") == [
        "Night Shift Forklift Operator",
        "Senior Java Developer",
    ]
    assert titles(owner=recruiter.user_id) == ["ICU Registered Nurse"]
    assert titles(priority="urgent") == ["ICU Registered Nurse"]
    assert titles(sort="priority")[0] == "ICU Registered Nurse"
    assert titles(status="active") == []
    assert (
        client.get(f"{API}/jobs", params={"owner": "nobody"}, headers=owner.headers).status_code
        == 400
    )


def test_the_intake_address_is_per_agency_and_can_be_rotated(client, owner, configure):
    first = client.get(f"{API}/intake-address", headers=owner.headers).json()
    assert first["address"].startswith("jobs+") and first["address"].endswith(
        "@inbound.staffpilot.local"
    )
    assert len(first["address"].split("+")[1].split("@")[0]) == 32
    assert first["enabled"] is False  # no INBOUND_WEBHOOK_SECRET in tests by default

    recruiter = invite_and_accept(client, owner)
    assert client.post(f"{API}/intake-address/rotate", headers=recruiter.headers).status_code == 403
    rotated = client.post(f"{API}/intake-address/rotate", headers=owner.headers).json()
    assert rotated["address"] != first["address"]

    other = signup(client, agency_name="Other Agency")
    assert (
        client.get(f"{API}/intake-address", headers=other.headers).json()["address"]
        != rotated["address"]
    )
