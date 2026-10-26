"""Consultant confirmation: the sheet, the ready rule, the consultant's link, and tenancy."""

import re

from app.modules.confirmations import service as confirmations_service
from tests.modules.matching.helpers import active_job
from tests.modules.submissions.helpers import bench_consultant, requirement
from tests.support import API, actions, signup

ANSWERS = ("location", "work_type", "pay_rate", "availability")


def start(client, account, job_id, candidate_id):
    return client.post(
        f"{API}/requirements/{job_id}/confirmations",
        json={"candidate_id": candidate_id},
        headers=account.headers,
    )


def patch(client, account, confirmation_id, **body):
    response = client.patch(
        f"{API}/confirmations/{confirmation_id}", json=body, headers=account.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def public_view(client, token):
    return client.get(f"{API}/confirm/{token}")


def token_of(link_url):
    return link_url.rsplit("/", 1)[1]


def opened(client, owner, job_id, candidate_id):
    response = start(client, owner, job_id, candidate_id)
    assert response.status_code == 201, response.text
    return response.json()


def test_opening_a_confirmation_gives_four_open_points_and_a_link(client):
    owner = signup(client)
    job = requirement(client, owner)
    sheet = opened(client, owner, job["id"], bench_consultant(owner))

    assert [item["key"] for item in sheet["items"]] == list(ANSWERS)
    assert all(item["answer"] is None for item in sheet["items"])
    assert all(item["label"] for item in sheet["items"])
    assert sheet["ready"] is False and sheet["sent_at"] is None
    assert re.fullmatch(r"[0-9a-f]{32}", token_of(sheet["link_url"]))


def test_opening_again_returns_the_same_confirmation(client):
    owner = signup(client)
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)
    first = opened(client, owner, job["id"], candidate_id)
    again = opened(client, owner, job["id"], candidate_id)
    assert first["id"] == again["id"] and first["link_url"] == again["link_url"]


def test_a_request_that_loses_the_open_race_returns_the_row_that_won(client, monkeypatch):
    owner = signup(client)
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)
    first = opened(client, owner, job["id"], candidate_id)

    # Simulate the race: this request's read ran before the other request's insert, so its own
    # insert collides with the open confirmation and must not surface as a 500.
    real_open_row = confirmations_service._open_row
    reads = []

    def missed_first_read(db, job_id, consultant_id):
        reads.append(consultant_id)
        return None if len(reads) == 1 else real_open_row(db, job_id, consultant_id)

    monkeypatch.setattr(confirmations_service, "_open_row", missed_first_read)
    again = opened(client, owner, job["id"], candidate_id)
    assert again["id"] == first["id"]
    assert len(reads) == 2


def test_ready_needs_all_four_answered_and_none_negotiating(client):
    owner = signup(client)
    job = requirement(client, owner)
    sheet = opened(client, owner, job["id"], bench_consultant(owner))
    cid = sheet["id"]

    assert (
        patch(client, owner, cid, location="yes", work_type="yes", pay_rate="negotiating")["ready"]
        is False
    )
    assert patch(client, owner, cid, availability="yes")["ready"] is False
    done = patch(client, owner, cid, pay_rate="yes")
    assert done["ready"] is True
    assert {item["key"]: item["answer"] for item in done["items"]} == {
        "location": "yes",
        "work_type": "yes",
        "pay_rate": "yes",
        "availability": "yes",
    }


def test_marking_sent_is_recorded_and_logged(client, admin_engine):
    owner = signup(client)
    job = requirement(client, owner)
    sheet = opened(client, owner, job["id"], bench_consultant(owner))
    response = client.post(f"{API}/confirmations/{sheet['id']}/sent", headers=owner.headers)
    assert response.status_code == 200 and response.json()["sent_at"] is not None
    logged = actions(admin_engine, owner.agency_id)
    assert {"consultant_confirmation.created", "consultant_confirmation.sent"} <= set(logged)


def test_the_consultant_link_shows_only_the_questions_and_takes_answers(client):
    owner = signup(client)
    job = requirement(client, owner)
    sheet = opened(client, owner, job["id"], bench_consultant(owner))
    token = token_of(sheet["link_url"])

    view = public_view(client, token)
    assert view.status_code == 200
    body = view.json()
    assert body["answered"] == 0 and body["total"] == 4
    assert body["role_title"] == job["title"]
    text = view.text.lower()
    assert "srikanth" not in text and "rivulet" not in text and "@" not in text

    answered = client.post(
        f"{API}/confirm/{token}/answers",
        json={"location": "yes", "pay_rate": "no", "notes": "Prefer mornings"},
    )
    assert answered.status_code == 200, answered.text
    assert answered.json()["answered"] == 2

    recruiter = client.get(f"{API}/requirements/{job['id']}/confirmations", headers=owner.headers)
    row = recruiter.json()["items"][0]
    assert {item["key"]: item["answer"] for item in row["items"]}["pay_rate"] == "no"
    assert row["notes"] == "Prefer mornings"


def test_an_unknown_or_malformed_link_is_not_found(client):
    assert public_view(client, "0" * 32).status_code == 404
    assert public_view(client, "not-a-token").status_code == 404


def test_only_requirements_have_confirmations_and_the_consultant_must_exist(client):
    owner = signup(client)
    client_job = active_job(client, owner)
    response = start(client, owner, client_job["id"], bench_consultant(owner))
    assert response.status_code == 404

    job = requirement(client, owner)
    assert (
        start(client, owner, job["id"], "00000000-0000-0000-0000-000000000000").status_code == 404
    )


def test_another_agency_cannot_read_or_change_a_confirmation(client):
    owner = signup(client)
    other = signup(client)
    job = requirement(client, owner)
    sheet = opened(client, owner, job["id"], bench_consultant(owner))

    assert (
        client.get(
            f"{API}/requirements/{job['id']}/confirmations", headers=other.headers
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"{API}/confirmations/{sheet['id']}", json={"location": "no"}, headers=other.headers
        ).status_code
        == 404
    )
    assert (
        client.post(f"{API}/confirmations/{sheet['id']}/sent", headers=other.headers).status_code
        == 404
    )
