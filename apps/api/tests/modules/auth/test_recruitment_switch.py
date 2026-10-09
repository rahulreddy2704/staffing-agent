"""The Recruitment switch and the bench_sales role: what each may reach in the API."""

import pytest
from sqlalchemy import text

from tests.modules.hotlists.helpers import open_requirement, sent
from tests.modules.jobs.helpers import (
    WEBHOOK_SECRET,
    answer_with,
    email_fields,
    intake_address,
    job_text,
    parsed_job,
    post_email,
)
from tests.modules.matching.helpers import active_job, add_candidate, matches
from tests.support import API, actions, invite_and_accept, signup

OFF = "Recruitment is turned off for this agency."
ROLE_BLOCKED = "Your role can't use the recruiting features."
JAVA = ["Java", "Spring Boot", "PostgreSQL"]


def set_recruitment(client, account, value: bool) -> dict:
    response = client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": value}, headers=account.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def agency_of(client, account) -> dict:
    return client.get(f"{API}/auth/me", headers=account.headers).json()["agency"]


@pytest.fixture
def world(client, admin_engine):
    """An agency with a client job order and a requirement, each with one match."""
    owner = signup(client)
    candidate = add_candidate(owner, "Uma Match", skills=JAVA, sms_opt_in=True)
    job = active_job(client, owner)
    requirement = open_requirement(client, owner, admin_engine, title="Java Developer C2C")
    [job_match] = matches(client, owner, job["id"])["items"]
    [requirement_match] = matches(client, owner, requirement)["items"]
    return {
        "owner": owner,
        "candidate": candidate,
        "job": job["id"],
        "job_match": job_match["id"],
        "requirement": requirement,
        "requirement_match": requirement_match["id"],
    }


def recruiting_calls(w: dict) -> list[tuple[str, str, dict]]:
    """Requests that only serve recruiting, for the client job order `w["job"]`."""
    job, match, candidate = w["job"], w["job_match"], w["candidate"]
    return [
        ("get", "/jobs", {}),
        ("post", "/jobs", {"json": {}}),
        ("post", "/jobs/intake/paste", {"json": {"text": "x" * 40}}),
        ("get", f"/jobs/{job}", {}),
        ("patch", f"/jobs/{job}", {"json": {"title": "New title"}}),
        ("post", f"/jobs/{job}/activate", {}),
        ("post", f"/jobs/{job}/reparse", {}),
        ("get", f"/jobs/{job}/activity", {}),
        ("get", "/intake-address", {}),
        ("post", "/intake-address/rotate", {}),
        ("get", f"/jobs/{job}/matches", {}),
        ("post", f"/jobs/{job}/matches/run", {}),
        ("patch", f"/matches/{match}", {"json": {"status": "shortlisted"}}),
        ("post", f"/matches/{match}/contacted", {"json": {"channel": "call"}}),
        ("post", f"/jobs/{job}/outreach", {"json": {}}),
        ("get", f"/jobs/{job}/outreach", {}),
        ("get", "/outreach/settings", {}),
        ("get", "/outreach/templates", {}),
        ("get", "/inbox/threads", {}),
        ("get", f"/candidates/{candidate}/threads", {}),
        ("get", f"/jobs/{job}/prescreens", {}),
        ("get", "/prescreen/settings", {}),
        ("get", "/submittals", {}),
        ("get", "/submittals/settings", {}),
        ("post", f"/jobs/{job}/candidates/{candidate}/submittal", {"json": {}}),
    ]


def test_signup_follows_the_new_agency_default(client, configure):
    assert agency_of(client, signup(client))["recruitment_enabled"] is True
    configure(new_agency_recruitment_enabled="false")
    assert agency_of(client, signup(client))["recruitment_enabled"] is False


def test_an_agency_with_no_value_keeps_recruitment_on(client, admin_engine):
    owner = signup(client)
    with admin_engine.begin() as conn:
        conn.execute(
            text("UPDATE agencies SET settings = '{}'::jsonb WHERE id = :id"),
            {"id": owner.agency_id},
        )
    assert agency_of(client, owner)["recruitment_enabled"] is True
    assert client.get(f"{API}/jobs", headers=owner.headers).status_code == 200


def test_only_owners_and_admins_switch_it(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    response = client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": False}, headers=recruiter.headers
    )
    assert response.status_code == 403

    assert set_recruitment(client, owner, False)["recruitment_enabled"] is False
    assert agency_of(client, recruiter)["recruitment_enabled"] is False
    set_recruitment(client, owner, False)  # the same value writes nothing
    assert actions(admin_engine, owner.agency_id).count("agency.settings_updated") == 1

    assert set_recruitment(client, owner, True)["recruitment_enabled"] is True
    assert client.get(f"{API}/jobs", headers=recruiter.headers).status_code == 200


def test_every_recruiting_route_is_blocked_while_it_is_off(client, world):
    owner = world["owner"]
    set_recruitment(client, owner, False)
    for method, path, kwargs in recruiting_calls(world):
        response = client.request(method, f"{API}{path}", headers=owner.headers, **kwargs)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["detail"] == OFF, (method, path)


def test_bench_sales_keeps_working_while_it_is_off(client, world):
    owner, requirement = world["owner"], world["requirement"]
    set_recruitment(client, owner, False)
    ok = [
        ("get", "/auth/me", {}),
        ("get", "/candidates", {}),
        ("get", "/bench", {}),
        ("get", "/requirements", {}),
        ("get", "/hotlists", {}),
        ("get", "/submissions", {}),
        ("get", "/jobs", {"params": {"kind": "external_requirement"}}),
        # A requirement is a job order of another kind: its job-keyed routes stay open.
        ("get", f"/jobs/{requirement}", {}),
        ("get", f"/jobs/{requirement}/activity", {}),
        ("get", f"/jobs/{requirement}/matches", {}),
        ("patch", f"/matches/{world['requirement_match']}", {"json": {"status": "shortlisted"}}),
        ("post", f"/jobs/{requirement}/matches/run", {}),  # last: a re-run replaces match ids
    ]
    for method, path, kwargs in ok:
        response = client.request(method, f"{API}{path}", headers=owner.headers, **kwargs)
        assert response.status_code in (200, 202), (method, path, response.text)


def test_the_public_candidate_routes_stay_open(client, world):
    set_recruitment(client, world["owner"], False)
    # Unknown tokens, so a 404 is the answer; what matters is that it isn't a 401 or 403.
    for method, path in (("get", "/screens/nope"), ("get", "/unsubscribe/nope")):
        assert client.request(method, f"{API}{path}").status_code == 404, path


def test_a_job_email_is_ignored_while_it_is_off(client, owner_with_webhook, llm, admin_engine):
    owner = owner_with_webhook
    job = parsed_job()
    answer_with(llm, job)
    address = intake_address(client, owner)
    set_recruitment(client, owner, False)

    response = post_email(client, email_fields(address, job_text(job)))
    assert response.status_code == 200 and response.json() == {"status": "ignored"}
    with admin_engine.begin() as conn:
        count = conn.execute(text("SELECT count(*) FROM job_orders")).scalar_one()
    assert count == 0

    set_recruitment(client, owner, True)
    assert post_email(client, email_fields(address, job_text(job))).json() == {"status": "created"}


@pytest.fixture
def owner_with_webhook(client, configure):
    configure(inbound_webhook_secret=WEBHOOK_SECRET)
    return signup(client)


def test_a_bench_sales_user_reaches_the_bench_but_not_recruiting(client, world):
    owner, requirement = world["owner"], world["requirement"]
    bench = invite_and_accept(client, owner, role="bench_sales", name="Bea Bench")
    assert (
        client.get(f"{API}/auth/me", headers=bench.headers).json()["user"]["role"] == "bench_sales"
    )

    # Recruiting is on for the agency, and still closed to this role.
    for method, path, kwargs in recruiting_calls(world):
        response = client.request(method, f"{API}{path}", headers=bench.headers, **kwargs)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["detail"] == ROLE_BLOCKED, (method, path)

    for method, path, kwargs in (
        ("get", "/candidates", {}),
        ("get", "/bench", {}),
        ("get", "/requirements", {}),
        ("get", "/submissions", {}),
        ("get", "/jobs", {"params": {"kind": "external_requirement"}}),
        ("get", f"/jobs/{requirement}/matches", {}),
        ("patch", f"/matches/{world['requirement_match']}", {"json": {"status": "shortlisted"}}),
    ):
        response = client.request(method, f"{API}{path}", headers=bench.headers, **kwargs)
        assert response.status_code == 200, (method, path, response.text)

    # Not an admin: no agency settings.
    response = client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": False}, headers=bench.headers
    )
    assert response.status_code == 403


def test_a_recruiter_keeps_everything(client, world):
    recruiter = invite_and_accept(client, world["owner"])
    for method, path, kwargs in recruiting_calls(world)[:4]:
        response = client.request(method, f"{API}{path}", headers=recruiter.headers, **kwargs)
        assert response.status_code != 403, (method, path)


def test_client_submittals_stay_out_of_reach_of_the_bench_role_and_an_off_agency(
    client, world, admin_engine
):
    owner, job, candidate = world["owner"], world["job"], world["candidate"]
    sent(owner, candidate, job, "Acme Corp")
    bench = invite_and_accept(client, owner, role="bench_sales", name="Bea Bench")

    def board(account):
        response = client.get(f"{API}/submissions", headers=account.headers)
        assert response.status_code == 200, response.text
        return response.json()["items"]

    [submission] = board(owner)
    assert board(bench) == []
    one = f"{API}/submissions/{submission['id']}"
    assert client.get(one, headers=bench.headers).status_code == 403
    assert client.post(f"{one}/withdraw", json={}, headers=bench.headers).status_code == 403
    pair = f"{API}/jobs/{job}/candidates/{candidate}"
    for method, url in (
        ("get", f"{API}/jobs/{job}/submissions"),
        ("post", f"{pair}/apply"),
        ("get", f"{pair}/preparation"),
        ("post", f"{pair}/tailored-resumes"),
    ):
        response = client.request(method, url, headers=bench.headers, json=None)
        assert response.status_code == 403, (method, url, response.text)
    subs = client.get(f"{API}/candidates/{candidate}/submissions", headers=bench.headers)
    assert subs.json()["items"] == []

    # The same rows are hidden from an agency with Recruitment off, and come back when it is on.
    set_recruitment(client, owner, False)
    assert board(owner) == []
    assert client.get(one, headers=owner.headers).status_code == 403
    set_recruitment(client, owner, True)
    assert len(board(owner)) == 1

    # A requirement's submissions stay open to everyone.
    requirement = world["requirement"]
    for account in (bench, owner):
        response = client.get(f"{API}/jobs/{requirement}/submissions", headers=account.headers)
        assert response.status_code == 200


def test_hotlists_show_requirements_only_to_users_without_recruitment(client, world):
    owner, candidate = world["owner"], world["candidate"]
    requirement = world["requirement"]
    client.patch(
        f"{API}/candidates/{candidate}",
        json={"is_bench": True, "bench_status": "marketing"},
        headers=owner.headers,
    )
    bench = invite_and_accept(client, owner, role="bench_sales", name="Bea Bench")
    client.post(f"{API}/candidates/{candidate}/hotlist/refresh", headers=owner.headers)

    def listed(account):
        body = client.get(f"{API}/candidates/{candidate}/hotlist", headers=account.headers).json()
        return {item["job"]["id"] for item in body["items"]}

    assert {world["job"], requirement} >= listed(owner) >= {requirement}
    assert listed(bench) <= {requirement}
    set_recruitment(client, owner, False)
    assert listed(owner) <= {requirement}
