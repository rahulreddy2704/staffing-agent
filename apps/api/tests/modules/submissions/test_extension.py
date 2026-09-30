"""The Chrome extension's API: tokens made in the portal, prepared submissions it fills forms
from, the resume it attaches, and "I submitted it"."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.modules.submissions.helpers import (
    RESUME_BYTES,
    applied,
    apply,
    bench_consultant,
    requirement,
    set_job,
)
from tests.support import API, actions, execute_as_owner, invite_and_accept, signup

DICE_JOB = "https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000001"
DICE_APPLY = "https://www.dice.com/job-applications/1a2b3c4d-0000-4000-8000-000000000001/wizard"


def _token(client, account, label="Chrome on my laptop") -> str:
    response = client.post(
        f"{API}/me/extension-tokens", json={"label": label}, headers=account.headers
    )
    assert response.status_code == 201, response.text
    return response.json()["token"]


def _ext(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_a_token_is_shown_once_and_stored_as_a_hash(client, owner, admin_engine):
    response = client.post(
        f"{API}/me/extension-tokens", json={"label": "Work laptop"}, headers=owner.headers
    )

    body = response.json()
    assert body["token"].startswith("spx_") and len(body["token"]) > 40
    assert body["token_prefix"] == body["token"][:8]
    listed = client.get(f"{API}/me/extension-tokens", headers=owner.headers).json()["items"]
    assert [item["label"] for item in listed] == ["Work laptop"]
    assert "token" not in listed[0]
    with admin_engine.begin() as conn:
        stored = conn.execute(text("SELECT token_hash FROM extension_tokens")).scalar_one()
    assert stored != body["token"] and len(stored) == 64
    assert "extension_token.created" in actions(admin_engine, owner.agency_id)


def test_the_extension_signs_in_with_its_token_only(client, owner):
    token = _token(client, owner)

    me = client.get(f"{API}/extension/me", headers=_ext(token))
    with_session = client.get(f"{API}/extension/me", headers=owner.headers)
    elsewhere = client.get(f"{API}/jobs", headers=_ext(token))

    assert me.status_code == 200
    assert me.json()["user"]["id"] == owner.user_id
    assert me.json()["agency"]["name"] == "Acme Staffing"
    assert with_session.status_code == 401
    assert elsewhere.status_code == 401


def test_revoked_and_expired_tokens_stop_working(client, owner, admin_engine):
    revoked, expired = _token(client, owner, "one"), _token(client, owner, "two")
    token_id = client.get(f"{API}/me/extension-tokens", headers=owner.headers).json()["items"][-1][
        "id"
    ]

    client.delete(f"{API}/me/extension-tokens/{token_id}", headers=owner.headers)
    execute_as_owner(
        admin_engine,
        "UPDATE extension_tokens SET expires_at = :past WHERE label = 'two'",
        past=datetime.now(UTC) - timedelta(minutes=1),
    )

    for token in (revoked, expired):
        response = client.get(f"{API}/extension/me", headers=_ext(token))
        assert response.status_code == 401
        assert "disconnected" in response.json()["detail"]
    assert client.get(f"{API}/me/extension-tokens", headers=owner.headers).json()["items"] == []


def test_a_deactivated_user_s_token_stops_working(client, owner, admin_engine):
    recruiter = invite_and_accept(client, owner)
    token = _token(client, recruiter)
    execute_as_owner(
        admin_engine, "UPDATE users SET is_active = false WHERE id = :id", id=recruiter.user_id
    )

    assert client.get(f"{API}/extension/me", headers=_ext(token)).status_code == 401


def test_prepared_submissions_come_with_what_the_form_needs(client, owner, admin_engine):
    job = requirement(client, owner, posting_url=DICE_JOB)
    set_job(admin_engine, job["id"], apply_method="portal")
    other = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    ravi = bench_consultant(owner)
    apply(client, owner, other["id"], ravi, rate_submitted=60)
    apply(client, owner, job["id"], ravi, rate_submitted=65)
    token = _token(client, owner)

    items = client.get(
        f"{API}/extension/submissions", params={"url": DICE_APPLY}, headers=_ext(token)
    ).json()["items"]

    assert [item["matches_page"] for item in items] == [True, False]
    first = items[0]
    assert (first["method"], first["posting_url"]) == ("portal", DICE_JOB)
    assert first["job"]["title"] == "Senior Java Developer"
    assert first["rate"] == {"amount": "65.00", "unit": "hour"}
    candidate = first["candidate"]
    assert (candidate["first_name"], candidate["last_name"]) == ("Ravi", "Kumar")
    assert candidate["email"].endswith("@example.com")
    assert candidate["work_authorization"] == "H1B"
    assert candidate["requires_sponsorship"] is True
    assert first["resume"] == {
        "filename": "Ravi Kumar - Resume.pdf",
        "content_type": "application/pdf",
        "kind": "base",
    }


def test_only_the_users_own_ready_submissions_are_offered(client, owner):
    recruiter = invite_and_accept(client, owner)
    job = requirement(client, owner)
    apply(client, owner, job["id"], bench_consultant(owner))
    mine = apply(client, recruiter, job["id"], bench_consultant(owner, "Priya Shah")).json()
    done = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    applied(client, recruiter, done["id"], bench_consultant(owner, "Sam Ortiz"))

    items = client.get(
        f"{API}/extension/submissions", headers=_ext(_token(client, recruiter))
    ).json()["items"]

    assert [item["id"] for item in items] == [mine["submission"]["id"]]


def test_the_extension_downloads_the_resume_and_reports_the_submit(client, owner, admin_engine):
    job = requirement(client, owner, posting_url=DICE_JOB)
    candidate_id = bench_consultant(owner)
    ready = apply(client, owner, job["id"], candidate_id).json()["submission"]
    token = _token(client, owner)

    resume = client.get(f"{API}/extension/submissions/{ready['id']}/resume", headers=_ext(token))
    done = client.post(
        f"{API}/extension/submissions/{ready['id']}/applied", json={}, headers=_ext(token)
    )
    again = client.post(
        f"{API}/extension/submissions/{ready['id']}/applied", json={}, headers=_ext(token)
    )

    assert resume.status_code == 200 and resume.content == RESUME_BYTES
    assert done.status_code == 200
    assert done.json()["status"] == "applied" and done.json()["applied_at"] is not None
    assert again.json()["applied_at"] == done.json()["applied_at"]
    submission = client.get(f"{API}/submissions/{ready['id']}", headers=owner.headers).json()
    assert submission["applied_via"] == "extension"
    assert actions(admin_engine, owner.agency_id).count("submission.applied") == 1


def test_the_extension_is_held_to_rule_18_too(client, owner):
    job = requirement(client, owner)
    other = requirement(
        client, owner, vendor="Nimbus Staffing", contact="k@nimbus.example", title="Java Lead"
    )
    candidate_id = bench_consultant(owner)
    ready = apply(client, owner, other["id"], candidate_id).json()["submission"]
    applied(client, owner, job["id"], candidate_id)

    response = client.post(
        f"{API}/extension/submissions/{ready['id']}/applied",
        json={},
        headers=_ext(_token(client, owner)),
    )

    assert response.status_code == 409


def test_a_token_reaches_nothing_in_another_agency_or_of_another_user(client, owner):
    job = requirement(client, owner)
    ready = apply(client, owner, job["id"], bench_consultant(owner)).json()["submission"]
    other_agency = signup(client, agency_name="Other Staffing")
    teammate = invite_and_accept(client, owner)

    for account in (other_agency, teammate):
        token = _token(client, account)
        path = f"{API}/extension/submissions/{ready['id']}"
        assert client.get(f"{path}/resume", headers=_ext(token)).status_code == 404
        assert client.post(f"{path}/applied", json={}, headers=_ext(token)).status_code == 404


def test_last_used_is_recorded(client, owner, admin_engine):
    token = _token(client, owner)

    client.get(f"{API}/extension/me", headers=_ext(token))

    with admin_engine.begin() as conn:
        used = conn.execute(text("SELECT last_used_at FROM extension_tokens")).scalar_one()
    assert used is not None


def test_too_many_tokens_are_refused(client, owner):
    for number in range(10):
        _token(client, owner, f"device {number}")

    response = client.post(
        f"{API}/me/extension-tokens", json={"label": "one more"}, headers=owner.headers
    )

    assert response.status_code == 400
