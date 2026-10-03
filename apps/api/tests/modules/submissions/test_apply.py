"""Applying a bench consultant: the ready submission, "Applied? Yes", and rule 18."""

import uuid
from datetime import UTC, datetime, timedelta

from app.modules.submissions import prepared
from tests.modules.matching.helpers import matches, ranked_ids, rerun
from tests.modules.submissions.helpers import (
    RESUME_BYTES,
    applied,
    apply,
    bench_consultant,
    requirement,
    set_job,
)
from tests.support import API, activity_rows, signup


def test_apply_prepares_a_ready_submission_with_an_email_draft(client, owner, admin_engine):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)

    response = apply(client, owner, job["id"], candidate_id, rate_submitted=65, rtr_confirmed=True)

    assert response.status_code == 200, response.text
    body = response.json()
    submission = body["submission"]
    assert submission["status"] == "ready"
    assert (submission["method"], submission["end_client"]) == (
        "email",
        "Harrowgate Financial Services",
    )
    assert submission["vendor_contact_email"] == "srikanth@rivulettech.example"
    assert (submission["rate_submitted"], submission["rate_unit"]) == ("65.00", "hour")
    assert submission["rtr_confirmed_at"] is not None
    assert submission["applied_at"] is None
    assert body["target"] == {"method": "email", "url": None, "site": None, "label": "Email vendor"}
    assert body["resume"] == {
        "kind": "base",
        "filename": "Ravi Kumar - Resume.pdf",
        "download_url": f"/api/v1/submissions/{submission['id']}/resume",
    }
    assert body["readiness"] is None
    draft = body["email_draft"]
    assert draft["to"] == "srikanth@rivulettech.example"
    assert draft["subject"] == "Senior Java Developer – Ravi Kumar – H1B – $65/hr C2C"
    assert draft["body"].startswith("Hi Srikanth,")
    for line in (
        "Work authorization: H1B",
        "Experience: 8 years",
        "Rate: $65/hr C2C",
        "Availability: Immediately",
        "End client: Harrowgate Financial Services",
        "Ravi has given Acme Staffing the right to represent them for this role.",
    ):
        assert line in draft["body"]
    assert draft["from_email"] is None  # no mailbox connected yet
    created = [
        row
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["entity_type"] == "submission"
    ]
    assert [row["action"] for row in created] == ["submission.created"]


def test_the_draft_leaves_out_what_is_not_known(client, owner):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner, work_authorization=None, skills=[])

    draft = apply(client, owner, job["id"], candidate_id).json()["email_draft"]

    assert "Work authorization" not in draft["body"]
    assert "Rate:" not in draft["body"]
    assert "Skills:" not in draft["body"]
    assert "right to represent" not in draft["body"]
    assert draft["subject"] == "Senior Java Developer – Ravi Kumar"


def test_a_portal_requirement_opens_its_posting(client, owner, admin_engine):
    job = requirement(
        client,
        owner,
        posting_url="https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000001",
    )
    set_job(admin_engine, job["id"], apply_method="portal")

    body = apply(client, owner, job["id"], bench_consultant(owner)).json()

    assert body["target"] == {
        "method": "portal",
        "url": "https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000001",
        "site": "Dice",
        "label": "Apply on Dice",
    }


def test_a_link_that_is_not_http_is_never_offered(client, owner, admin_engine):
    job = requirement(client, owner)
    set_job(admin_engine, job["id"], apply_method="portal", posting_url="javascript:alert(1)")

    body = apply(client, owner, job["id"], bench_consultant(owner)).json()

    assert body["target"]["url"] is None
    assert body["target"]["label"] == "Record application"
    assert body["submission"]["posting_url"] is None


def test_applying_again_updates_the_same_ready_submission(client, owner, admin_engine):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)
    first = apply(client, owner, job["id"], candidate_id).json()["submission"]

    again = apply(client, owner, job["id"], candidate_id).json()["submission"]
    changed = apply(client, owner, job["id"], candidate_id, rate_submitted=70).json()["submission"]

    assert again["id"] == first["id"] == changed["id"]
    assert changed["rate_submitted"] == "70.00"
    actions = [
        (row["action"], row["metadata"].get("fields"))
        for row in activity_rows(admin_engine, owner.agency_id)
        if row["entity_type"] == "submission"
    ]
    assert sorted(actions, key=str) == sorted(
        [("submission.created", None), ("submission.updated", ["rate_submitted", "rate_unit"])],
        key=str,
    )


def test_applied_yes_moves_it_to_applied(client, owner, admin_engine):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)

    submission = applied(client, owner, job["id"], candidate_id)

    assert submission["status"] == "applied"
    assert submission["applied_via"] == "portal"
    assert submission["applied_by"]["id"] == owner.user_id
    assert submission["applied_at"] is not None
    # The consultant's bench status is the recruiter's to change: they stay in matching.
    assert submission["candidate"]["bench_status"] == "on_bench"
    rows = activity_rows(admin_engine, owner.agency_id)
    applied_row = next(row for row in rows if row["action"] == "submission.applied")
    assert applied_row["metadata"]["from"] == "ready" and applied_row["metadata"]["to"] == "applied"
    assert applied_row["metadata"]["via"] == "portal"
    assert "candidate.bench_status_changed" not in [row["action"] for row in rows]


def test_confirming_twice_changes_nothing(client, owner, admin_engine):
    job = requirement(client, owner)
    submission = applied(client, owner, job["id"], bench_consultant(owner))

    again = client.post(
        f"{API}/submissions/{submission['id']}/applied", json={}, headers=owner.headers
    )

    assert again.status_code == 200
    assert again.json()["applied_at"] == submission["applied_at"]
    actions = [row["action"] for row in activity_rows(admin_engine, owner.agency_id)]
    assert actions.count("submission.applied") == 1


def test_once_applied_the_same_requirement_cannot_be_prepared_again(client, owner):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)
    applied(client, owner, job["id"], candidate_id)

    response = apply(client, owner, job["id"], candidate_id)

    assert response.status_code == 409


def test_the_same_end_client_through_another_vendor_is_blocked(client, owner):
    """Rule 18: across vendors, a consultant goes to an end client once."""
    first = requirement(client, owner, end_client="Bank of Harrowgate, N.A.")
    other_vendor = requirement(
        client,
        owner,
        end_client="The Bank of Harrowgate",
        vendor="Nimbus Staffing",
        contact="kavya@nimbus.example",
        title="Java Microservices Engineer",
        location="Remote",
    )
    candidate_id = bench_consultant(owner)
    applied(client, owner, first["id"], candidate_id)

    response = apply(client, owner, other_vendor["id"], candidate_id)

    assert response.status_code == 409
    assert (
        "Ravi Kumar was already submitted to Bank of Harrowgate, N.A" in response.json()["detail"]
    )


def test_two_ready_submissions_for_one_end_client_only_one_can_go_out(client, owner):
    first = requirement(client, owner)
    second = requirement(
        client, owner, vendor="Nimbus Staffing", contact="kavya@nimbus.example", title="Java Lead"
    )
    candidate_id = bench_consultant(owner)
    ready_one = apply(client, owner, first["id"], candidate_id).json()["submission"]
    ready_two = apply(client, owner, second["id"], candidate_id).json()["submission"]

    ok = client.post(f"{API}/submissions/{ready_one['id']}/applied", json={}, headers=owner.headers)
    blocked = client.post(
        f"{API}/submissions/{ready_two['id']}/applied", json={}, headers=owner.headers
    )

    assert ok.status_code == 200
    assert blocked.status_code == 409
    assert (
        client.get(f"{API}/submissions/{ready_two['id']}", headers=owner.headers).json()["status"]
        == "ready"
    )


def test_the_same_role_without_a_named_client_is_blocked_through_its_group(
    client, owner, admin_engine
):
    first = requirement(client, owner, end_client="Confidential")
    second = requirement(
        client,
        owner,
        end_client="Confidential",
        vendor="Nimbus Staffing",
        contact="k@nimbus.example",
        title="Java Lead",
    )
    set_job(admin_engine, second["id"], dedupe_group_id=first["id"])
    set_job(admin_engine, first["id"], dedupe_group_id=first["id"])
    candidate_id = bench_consultant(owner)
    applied(client, owner, first["id"], candidate_id)

    assert apply(client, owner, second["id"], candidate_id).status_code == 409


def test_an_unnamed_client_alone_does_not_block_other_roles(client, owner):
    first = requirement(client, owner, end_client="Confidential")
    other = requirement(
        client,
        owner,
        end_client="Undisclosed",
        vendor="Nimbus Staffing",
        contact="k@nimbus.example",
        title="Data Engineer",
        location="Austin, TX",
    )
    candidate_id = bench_consultant(owner)
    applied(client, owner, first["id"], candidate_id)

    assert apply(client, owner, other["id"], candidate_id).status_code == 200


def test_withdrawing_before_it_went_out_frees_the_end_client(client, owner, admin_engine):
    job = requirement(client, owner)
    other = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    candidate_id = bench_consultant(owner)
    ready = apply(client, owner, job["id"], candidate_id).json()["submission"]

    withdrawn = client.post(
        f"{API}/submissions/{ready['id']}/withdraw",
        json={"reason": "Rate too low"},
        headers=owner.headers,
    )

    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "withdrawn"
    assert apply(client, owner, other["id"], candidate_id).status_code == 200
    # And a new submission can be prepared for the same requirement.
    assert apply(client, owner, job["id"], candidate_id).json()["submission"]["id"] != ready["id"]
    row = next(
        r
        for r in activity_rows(admin_engine, owner.agency_id)
        if r["metadata"].get("to") == "withdrawn"
    )
    assert row["metadata"]["note"] == "Rate too low"


def test_withdrawing_after_it_went_out_still_blocks_the_end_client(client, owner):
    job = requirement(client, owner)
    other = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    candidate_id = bench_consultant(owner)
    submission = applied(client, owner, job["id"], candidate_id)
    client.post(
        f"{API}/submissions/{submission['id']}/withdraw",
        json={"reason": "Consultant withdrew"},
        headers=owner.headers,
    )

    assert apply(client, owner, other["id"], candidate_id).status_code == 409


def test_the_recruiter_can_name_the_end_client_when_the_posting_does_not(client, owner):
    job = requirement(client, owner, end_client="Confidential")
    other = requirement(
        client,
        owner,
        end_client="Northwind Bank",
        vendor="Nimbus Staffing",
        contact="k@nimbus.example",
        title="Java Lead",
    )
    candidate_id = bench_consultant(owner)

    submission = applied(client, owner, job["id"], candidate_id, end_client="Northwind Bank Inc.")

    assert submission["end_client"] == "Northwind Bank Inc."
    assert apply(client, owner, other["id"], candidate_id).status_code == 409


def test_failed_checks_block_apply_and_an_override_lets_it_through(client, owner, monkeypatch):
    job = requirement(client, owner)
    candidate_id = bench_consultant(owner)
    tailored_id = "00000000-0000-4000-8000-00000000abcd"
    result = {"status": "failed"}
    monkeypatch.setattr(
        prepared,
        "readiness",
        lambda db, **_: prepared.Readiness(
            status=result["status"],
            blocking=["visa: H1B is refused"] if result["status"] == "failed" else [],
            tailored_resume_id=uuid.UUID(tailored_id),
        ),
    )

    blocked = apply(client, owner, job["id"], candidate_id)
    result["status"] = "overridden"
    allowed = apply(client, owner, job["id"], candidate_id)

    assert blocked.status_code == 400
    assert "visa: H1B is refused" in blocked.json()["detail"]
    assert allowed.status_code == 200
    assert allowed.json()["readiness"] == {"status": "overridden", "blocking": []}
    assert allowed.json()["submission"]["tailored_resume_id"] == tailored_id


def test_only_live_requirements_and_available_consultants(client, owner, admin_engine):
    job = requirement(client, owner)
    expired = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    set_job(admin_engine, expired["id"], expires_at=datetime.now(UTC) - timedelta(days=1))
    placed = bench_consultant(owner, "Priya Shah", bench_status=None, status="placed")
    banned = bench_consultant(owner, "Sam Ortiz", status="do_not_use")

    assert (
        apply(client, owner, expired["id"], bench_consultant(owner)).json()["detail"]
        == "This requirement has expired."
    )
    assert apply(client, owner, job["id"], placed).json()["detail"] == "This consultant is placed."
    assert (
        apply(client, owner, job["id"], banned).json()["detail"]
        == "This consultant is marked do not use."
    )


def test_the_resume_download_is_the_consultants_own_file(client, owner):
    job = requirement(client, owner)
    submission = apply(client, owner, job["id"], bench_consultant(owner)).json()["submission"]

    response = client.get(f"{API}/submissions/{submission['id']}/resume", headers=owner.headers)

    assert response.status_code == 200
    assert response.content == RESUME_BYTES
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]


def test_a_consultant_without_a_resume_has_nothing_to_download(client, owner):
    job = requirement(client, owner)
    body = apply(client, owner, job["id"], bench_consultant(owner, resume=False)).json()

    response = client.get(
        f"{API}/submissions/{body['submission']['id']}/resume", headers=owner.headers
    )

    assert body["resume"] is None
    assert response.status_code == 404


def test_lists_by_requirement_and_by_consultant(client, owner):
    job = requirement(client, owner)
    ravi = bench_consultant(owner)
    priya = bench_consultant(owner, "Priya Shah")
    applied(client, owner, job["id"], ravi)
    apply(client, owner, job["id"], priya)

    by_job = client.get(f"{API}/jobs/{job['id']}/submissions", headers=owner.headers).json()
    by_candidate = client.get(f"{API}/candidates/{ravi}/submissions", headers=owner.headers).json()

    assert by_job["total"] == 2
    assert {item["candidate"]["full_name"]: item["status"] for item in by_job["items"]} == {
        "Ravi Kumar": "applied",
        "Priya Shah": "ready",
    }
    assert [item["job"]["id"] for item in by_candidate["items"]] == [job["id"]]


def test_another_agency_sees_none_of_it(client, owner):
    job = requirement(client, owner)
    submission = applied(client, owner, job["id"], bench_consultant(owner))
    other = signup(client, agency_name="Other Staffing")

    assert (
        client.get(f"{API}/submissions/{submission['id']}", headers=other.headers).status_code
        == 404
    )
    assert (
        client.get(f"{API}/jobs/{job['id']}/submissions", headers=other.headers).status_code == 404
    )
    assert apply(client, other, job["id"], submission["candidate"]["id"]).status_code == 404
    withdraw = client.post(
        f"{API}/submissions/{submission['id']}/withdraw",
        json={"reason": "x"},
        headers=other.headers,
    )
    assert withdraw.status_code == 404


def test_applying_moves_the_consultant_out_of_ranked_and_locks_the_match(client, owner):
    job = requirement(client, owner, location="Remote")
    candidate_id = bench_consultant(owner)
    rerun(client, owner, job["id"])
    assert ranked_ids(matches(client, owner, job["id"], status="new")) == [candidate_id]

    applied(client, owner, job["id"], candidate_id)

    listing = matches(client, owner, job["id"])
    assert listing["counts"]["applied"] == 1 and listing["counts"]["new"] == 0
    match = matches(client, owner, job["id"], status="applied")["items"][0]
    assert match["candidate"]["id"] == candidate_id
    response = client.patch(
        f"{API}/matches/{match['id']}", json={"status": "rejected"}, headers=owner.headers
    )
    assert response.status_code == 409
    assert "Submissions" in response.json()["detail"]
    contacted = client.post(
        f"{API}/matches/{match['id']}/contacted", json={"channel": "phone"}, headers=owner.headers
    )
    assert contacted.status_code == 409


def test_a_match_run_after_applying_lists_the_consultant_as_applied(client, owner):
    # Applied before the requirement's bench was ever matched (e.g. from a hotlist).
    job = requirement(client, owner, location="Remote")
    candidate_id = bench_consultant(owner)
    applied(client, owner, job["id"], candidate_id)

    rerun(client, owner, job["id"])

    listing = matches(client, owner, job["id"])
    assert [item["status"] for item in listing["items"]] == ["applied"]
    assert listing["counts"]["new"] == 0
