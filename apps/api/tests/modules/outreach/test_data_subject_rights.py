"""Data-subject requests on a candidate: export, delete (suppressions survive), anonymise.

Here rather than under candidates/ for the outreach fixtures (texts, STOP, the clock)."""

import uuid

import pytest

from app.modules.integrations.file_storage import StoredFileNotFound, get_file_storage
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import (
    candidates,
    contact,
    matched_job,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, execute_as_owner, invite_and_accept, signup

COUNTS = {
    "candidates": "SELECT count(*) AS n FROM candidates WHERE id = :c",
    "candidate_resumes": "SELECT count(*) AS n FROM candidate_resumes WHERE candidate_id = :c",
    "matches": "SELECT count(*) AS n FROM matches WHERE candidate_id = :c",
    "outreach_threads": "SELECT count(*) AS n FROM outreach_threads WHERE candidate_id = :c",
    "outreach_messages": "SELECT count(*) AS n FROM outreach_messages WHERE candidate_id = :c",
    "submissions": "SELECT count(*) AS n FROM submissions WHERE candidate_id = :c",
}


def _texted_and_stopped(client, sent, admin_engine):
    """A candidate with a stored resume, a match, a text thread and a STOP reply."""
    owner = signup(client)
    ready(client, owner)
    (candidate_id,) = candidates(owner, 1, resume_text="Casey Tester, Java developer")
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    assert len(sent.sms) == 1
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "STOP", sid="SM-stop-erase")
    key = rows(
        admin_engine,
        "SELECT file_key FROM candidate_resumes WHERE candidate_id = :c",
        c=candidate_id,
    )[0]["file_key"]
    get_file_storage().put(key, b"resume bytes", "text/plain")
    return owner, job, candidate_id, phone, key


def _counts(admin_engine, candidate_id):
    return {name: rows(admin_engine, sql, c=candidate_id)[0]["n"] for name, sql in COUNTS.items()}


def test_delete_removes_the_candidate_but_keeps_the_stop(client, sent, admin_engine):
    owner, _, candidate_id, phone, key = _texted_and_stopped(client, sent, admin_engine)
    before = _counts(admin_engine, candidate_id)
    assert before["matches"] and before["outreach_messages"] and before["candidate_resumes"]

    response = client.delete(f"{API}/candidates/{candidate_id}", headers=owner.headers)
    assert response.status_code == 204, response.text

    assert set(_counts(admin_engine, candidate_id).values()) == {0}
    with pytest.raises(StoredFileNotFound):
        get_file_storage().get(key)
    suppression = rows(
        admin_engine, "SELECT address, lifted_at, message_id FROM contact_suppressions"
    )
    assert suppression == [{"address": phone, "lifted_at": None, "message_id": None}]
    logged = rows(
        admin_engine,
        "SELECT metadata FROM activities WHERE action = 'candidate.deleted' AND entity_id = :c",
        c=candidate_id,
    )
    assert logged[0]["metadata"] == {"resumes": 1, "messages": 2}

    # The number stays blocked for a new record of the same person.
    again = add_candidate(owner, "Casey Again", skills=["Java"], sms_opt_in=True)
    execute_as_owner(
        admin_engine, "UPDATE candidates SET phones = ARRAY[:p] WHERE id = :c", p=phone, c=again
    )
    other = matched_job(client, owner, title="Backend Java Developer")
    plan = contact(client, owner, other["id"], channel="sms", dry_run=True)
    assert {e["block_reason"] for e in plan["entries"]} == {"opted_out"}


def test_delete_is_refused_once_submitted_and_anonymise_is_offered(client, sent, admin_engine):
    owner, job, candidate_id, phone, key = _texted_and_stopped(client, sent, admin_engine)
    execute_as_owner(
        admin_engine,
        "INSERT INTO submissions (id, agency_id, candidate_id, job_id, method, status,"
        " applied_at, applied_via, applied_by_user_id)"
        " VALUES (:id, :a, :c, :j, 'email', 'applied', now(), 'email', :u)",
        id=str(uuid.uuid4()),
        a=owner.agency_id,
        c=candidate_id,
        j=job["id"],
        u=owner.user_id,
    )
    refused = client.delete(f"{API}/candidates/{candidate_id}", headers=owner.headers)
    assert refused.status_code == 409
    assert "Anonymise" in refused.json()["detail"]

    done = client.post(f"{API}/candidates/{candidate_id}/anonymise", headers=owner.headers)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["full_name"] == "Anonymised candidate"
    assert body["emails"] == [] and body["phones"] == [] and body["skills"] == []
    assert body["sms_opt_in"] is False
    resume = rows(
        admin_engine,
        "SELECT raw_text, parsed_json FROM candidate_resumes WHERE candidate_id = :c",
        c=candidate_id,
    )
    assert resume == [{"raw_text": None, "parsed_json": None}]
    with pytest.raises(StoredFileNotFound):
        get_file_storage().get(key)
    assert _counts(admin_engine, candidate_id)["submissions"] == 1


def test_export_is_one_document_without_link_secrets(client, sent, admin_engine):
    owner, _, candidate_id, _, _ = _texted_and_stopped(client, sent, admin_engine)
    response = client.get(f"{API}/candidates/{candidate_id}/export", headers=owner.headers)
    assert response.status_code == 200, response.text
    assert "attachment" in response.headers["content-disposition"]
    document = response.json()
    assert set(document) == {"profile", "resumes", "messages", "matches", "screens", "submissions"}
    assert document["profile"]["full_name"] == "Casey0 Tester"
    assert len(document["messages"]) == 2 and len(document["matches"]) == 1
    assert "file_key" not in document["resumes"][0]
    assert "reply_token" not in document["messages"][0]
    assert "candidate.exported" in {
        r["action"] for r in rows(admin_engine, "SELECT action FROM activities")
    }


def test_only_owners_and_admins_of_the_same_agency(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    candidate_id = add_candidate(owner, "Casey Tester")
    stranger = signup(client)
    for method, path in (
        ("DELETE", ""),
        ("POST", "/anonymise"),
        ("GET", "/export"),
    ):
        url = f"{API}/candidates/{candidate_id}{path}"
        assert client.request(method, url, headers=recruiter.headers).status_code == 403
        assert client.request(method, url, headers=stranger.headers).status_code == 404
    assert rows(admin_engine, "SELECT count(*) AS n FROM candidates")[0]["n"] == 1
