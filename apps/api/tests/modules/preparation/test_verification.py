"""The verification checklist, overrides, right to represent and apply readiness."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.models import Candidate
from app.modules.preparation import checks
from app.modules.preparation.readiness import apply_readiness
from app.modules.submissions.duplicates import end_client_key
from app.modules.submissions.models import AppliedVia, ApplyMethod, Submission, SubmissionStatus
from tests.modules.preparation.helpers import (
    add_consultant,
    check,
    confirm_rtr,
    get_panel,
    java_requirement,
    open_panel,
    pair,
)
from tests.support import API, activity_rows, execute_as_owner, invite_and_accept, signup

NAMES = [
    "visa", "tax_terms", "rate", "location", "duplicate", "resume_fresh", "rtr", "must_have",
    "open",
]  # fmt: skip


def verify(client, account, job_id, candidate_id) -> dict:
    response = client.post(f"{pair(job_id, candidate_id)}/verifications", headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()


def override(client, account, verification_id, reason="Client confirmed H1B transfer is fine"):
    return client.post(
        f"{API}/verifications/{verification_id}/override",
        json={"reason": reason},
        headers=account.headers,
    )


def submit(account, candidate_id, job_id, *, end_client=None, days_ago=10, user_id=None):
    """A submission that already went out (BS5 writes these when a recruiter applies)."""
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        submission = Submission(
            id=uuid.uuid4(),
            candidate_id=uuid.UUID(candidate_id),
            job_id=uuid.UUID(job_id),
            end_client=end_client,
            end_client_key=end_client_key(end_client),
            method=ApplyMethod.EMAIL,
            status=SubmissionStatus.APPLIED,
            applied_at=datetime.now(UTC) - timedelta(days=days_ago),
            applied_via=AppliedVia.EMAIL,
            applied_by_user_id=uuid.UUID(user_id or account.user_id),
        )
        db.add(submission)
        log_activity(db, actor=Actor.system(), action="submission.applied",
                     entity_type="submission", entity_id=submission.id)  # fmt: skip
        db.commit()


def test_the_checklist_runs_every_check_in_order(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    verification = open_panel(client, account, job["id"], candidate_id)["verification"]
    assert [c["name"] for c in verification["checks"]] == NAMES
    statuses = {c["name"]: c["status"] for c in verification["checks"]}
    assert statuses == {
        "visa": "passed", "tax_terms": "unknown", "rate": "passed", "location": "passed",
        "duplicate": "passed", "resume_fresh": "passed", "rtr": "failed", "must_have": "passed",
        "open": "passed",
    }  # fmt: skip
    assert check(verification, "rate")["detail"] == "$60/hr minimum fits the job's $70/hr"
    assert check(verification, "must_have")["detail"] == "All 3 shown on the resume"
    assert verification["passed_all"] is False


def test_failures_say_why(client):
    account = signup(client)
    candidate_id = add_consultant(account, target_rate_min=90, target_rate_max=95)
    job = java_requirement(
        client, account, work_auth_allowed=["us_citizen", "green_card"],
        must_have_skills=["Java", "Terraform", "Kubernetes"],
    )  # fmt: skip
    verification = open_panel(client, account, job["id"], candidate_id)["verification"]
    assert check(verification, "visa") == {
        "name": "visa", "label": "Visa allowed for this role", "status": "failed",
        "detail": "Accepts Green card/US citizen only; consultant is H-1B",
    }  # fmt: skip
    assert check(verification, "rate")["status"] == "failed"
    assert check(verification, "must_have")["detail"] == "Not shown: Terraform, Kubernetes"


def test_an_old_resume_fails_the_freshness_check(client, admin_engine):
    account = signup(client)
    candidate_id = add_consultant(account)
    execute_as_owner(admin_engine, "UPDATE candidate_resumes SET created_at = now() - interval "
                     "'75 days' WHERE candidate_id = :id", id=candidate_id)  # fmt: skip
    job = java_requirement(client, account)
    fresh = check(open_panel(client, account, job["id"], candidate_id), "resume_fresh")
    assert fresh["status"] == "failed"
    assert fresh["detail"] == "Uploaded 75 days ago; ask for an update (limit 60 days)"


def test_confirming_the_rtr_passes_its_check_and_withdrawing_it_fails_it(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    candidate_id = add_consultant(owner)
    job = java_requirement(client, owner)
    open_panel(client, owner, job["id"], candidate_id)
    rtr = confirm_rtr(client, recruiter, job["id"], candidate_id)
    assert (rtr["method"], rtr["confirmed_by"]["name"]) == ("email", "Riley Recruiter")
    detail = check(verify(client, owner, job["id"], candidate_id), "rtr")["detail"]
    assert detail.startswith("Confirmed by email by Riley Recruiter on ")
    panel = get_panel(client, owner, job["id"], candidate_id)
    assert panel["readiness"] == {"status": "passed", "blocking": [], "tailored_resume_id": None}

    response = client.delete(f"{pair(job['id'], candidate_id)}/rtr", headers=owner.headers)
    assert response.status_code == 204
    assert check(verify(client, owner, job["id"], candidate_id), "rtr")["status"] == "failed"
    logged = [
        r for r in activity_rows(admin_engine, owner.agency_id) if r["action"].startswith("rtr.")
    ]
    assert [(r["action"], r["actor_user_id"]) for r in logged] == [
        ("rtr.confirmed", recruiter.user_id),
        ("rtr.withdrawn", owner.user_id),
    ] or [(r["action"], r["actor_user_id"]) for r in reversed(logged)] == [
        ("rtr.confirmed", recruiter.user_id),
        ("rtr.withdrawn", owner.user_id),
    ]


def test_every_override_is_logged_with_user_and_reason(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    candidate_id = add_consultant(owner)
    job = java_requirement(client, owner, work_auth_allowed=["us_citizen"])
    verification = open_panel(client, owner, job["id"], candidate_id)["verification"]
    assert get_panel(client, owner, job["id"], candidate_id)["readiness"]["status"] == "failed"

    assert override(client, recruiter, verification["id"], reason="  ").status_code == 422
    response = override(client, recruiter, verification["id"])
    assert response.status_code == 200, response.text
    overridden = response.json()
    assert overridden["overridden_by"]["name"] == "Riley Recruiter"
    assert overridden["override_reason"] == "Client confirmed H1B transfer is fine"
    assert overridden["overridden_checks"] == [
        "visa: Accepts US citizen only; consultant is H-1B",
        "rtr: Not confirmed: record the consultant's consent first",
    ]
    readiness = get_panel(client, owner, job["id"], candidate_id)["readiness"]
    assert readiness["status"] == "overridden"
    [row] = [r for r in activity_rows(admin_engine, owner.agency_id)
             if r["action"] == "verification.overridden"]  # fmt: skip
    assert row["actor_type"] == "user" and row["actor_user_id"] == recruiter.user_id
    assert row["metadata"]["reason"] == "Client confirmed H1B transfer is fine"
    assert row["metadata"]["checks"] == overridden["overridden_checks"]
    assert row["entity_id"] == candidate_id


def test_an_override_carries_over_only_for_the_same_failure(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    # $50 is below the consultant's $60 minimum even with the 10% leeway: the rate fails.
    job = java_requirement(client, account, pay_rate_max=50)
    verification = open_panel(client, account, job["id"], candidate_id)["verification"]
    assert override(client, account, verification["id"]).status_code == 200

    again = verify(client, account, job["id"], candidate_id)
    assert again["override_reason"] == "Client confirmed H1B transfer is fine"
    assert len(again["overridden_checks"]) == 2  # rate and rtr, unchanged
    assert get_panel(client, account, job["id"], candidate_id)["readiness"]["status"] == (
        "overridden"
    )

    # The consultant now asks for more: the rate check fails with a new reason.
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        candidate = db.get(Candidate, uuid.UUID(candidate_id))
        candidate.target_rate_min = 80
        candidate.target_rate_max = 90
        log_activity(db, actor=Actor.system(), action="candidate.updated",
                     entity_type="candidate", entity_id=candidate.id)  # fmt: skip
        db.commit()
    readiness = get_panel(client, account, job["id"], candidate_id)["readiness"]
    assert readiness["status"] == "failed"
    assert readiness["blocking"] == ["rate: $80/hr minimum is above the job's $50/hr"]


def test_only_the_latest_checklist_with_failures_can_be_overridden(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    old = open_panel(client, account, job["id"], candidate_id)["verification"]
    verify(client, account, job["id"], candidate_id)
    assert override(client, account, old["id"]).status_code == 409
    confirm_rtr(client, account, job["id"], candidate_id)
    passing = verify(client, account, job["id"], candidate_id)
    response = override(client, account, passing["id"])
    assert response.status_code == 409
    assert "nothing to override" in response.json()["detail"]


def test_readiness_is_not_verified_until_the_panel_opens(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        readiness = apply_readiness(db, candidate_id=uuid.UUID(candidate_id),
                                    job_id=uuid.UUID(job["id"]))  # fmt: skip
    assert readiness.status == "not_verified"
    assert readiness.verification_id is None


def test_the_duplicate_check_blocks_a_repeat_submission(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    job = java_requirement(client, account)
    submit(account, candidate_id, job["id"], end_client="Bank of X")
    confirm_rtr(client, account, job["id"], candidate_id)
    verification = open_panel(client, account, job["id"], candidate_id)["verification"]
    duplicate = check(verification, "duplicate")
    assert duplicate["status"] == "failed"
    assert duplicate["detail"].startswith("Already submitted to Bank of X on ")
    readiness = get_panel(client, account, job["id"], candidate_id)["readiness"]
    assert readiness["status"] == "failed"
    assert readiness["blocking"][0].startswith("duplicate: Already submitted to Bank of X")


def test_the_same_end_client_through_another_vendor_is_a_duplicate(client):
    account = signup(client)
    candidate_id = add_consultant(account)
    other_vendor = java_requirement(client, account, title="Java Engineer (Vendor B)")
    job = java_requirement(client, account)
    submit(account, candidate_id, other_vendor["id"], end_client="The Bank of X, Inc.")
    with tenant_session(uuid.UUID(account.agency_id)) as db:
        candidate = db.get(Candidate, uuid.UUID(candidate_id))
        # BS2 adds end_client to job orders; until then the check reads it off the job.
        requirement = SimpleNamespace(id=uuid.UUID(job["id"]), end_client="Bank of X")
        result = checks._duplicate(db, candidate, requirement)
        unrelated = SimpleNamespace(id=uuid.UUID(job["id"]), end_client="Other Corp")
        assert checks._duplicate(db, candidate, unrelated).status == "passed"
    assert result.status == "failed"
    assert result.detail.startswith("Already submitted to The Bank of X, Inc. on ")
