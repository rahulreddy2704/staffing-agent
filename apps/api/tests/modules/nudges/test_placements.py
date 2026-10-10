"""Placements: the start date and rates recorded with the `placed` status (BS6's tracker and
C6's submittal status share one code path) or afterwards."""

import pytest

from tests.modules.nudges.helpers import client_submission, world
from tests.modules.outreach.helpers import rows
from tests.modules.submittals.conftest import smtp  # noqa: F401
from tests.modules.submittals.helpers import (
    call,
    candidate,
    client_company,
    client_job,
    make,
)
from tests.support import API, actions, invite_and_accept, signup

PLACEMENT = {
    "start_date": "2030-03-04",
    "end_date": "2030-09-04",
    "bill_rate": "95",
    "pay_rate": "70",
}


@pytest.fixture
def placed_ready(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    sub = client_submission(w.owner, w.candidate_id, w.job["id"], clock)
    return w, sub


def set_status(client, account, sub, expect=200, **body):
    response = client.post(f"{API}/submissions/{sub}/status", json=body, headers=account.headers)
    assert response.status_code == expect, response.text
    return response.json()


def placement(client, account, sub):
    response = client.get(f"{API}/submissions/{sub}/placement", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_placing_a_submission_records_the_start_date_in_the_same_step(
    client, placed_ready, admin_engine
):
    w, sub = placed_ready
    assert placement(client, w.owner, sub) is None
    moved = set_status(client, w.owner, sub, status="placed", placement=PLACEMENT)
    assert moved["status"] == "placed"
    found = placement(client, w.owner, sub)
    assert found["start_date"] == "2030-03-04" and found["end_date"] == "2030-09-04"
    assert (found["bill_rate"], found["pay_rate"], found["rate_unit"]) == ("95.00", "70.00", "hour")
    assert found["status"] == "scheduled"
    log = actions(admin_engine, w.owner.agency_id)
    assert "placement.recorded" in log and log.count("submission.status_changed") == 1
    entry = [
        r
        for r in rows(
            admin_engine,
            "SELECT metadata FROM activities"
            " WHERE agency_id = :a AND action = 'placement.recorded'",
            a=w.owner.agency_id,
        )
    ][0]["metadata"]
    assert entry["candidate_id"] == w.candidate_id and entry["start_date"] == "2030-03-04"
    timeline = client.get(
        f"{API}/candidates/{w.candidate_id}/activity", headers=w.owner.headers
    ).json()["items"]
    assert "placement.recorded" in [a["action"] for a in timeline]


def test_placing_without_a_start_date_is_still_allowed(client, placed_ready):
    w, sub = placed_ready
    set_status(client, w.owner, sub, status="placed")
    assert placement(client, w.owner, sub) is None  # nothing to count from yet
    response = client.put(
        f"{API}/submissions/{sub}/placement",
        json={"start_date": "2030-03-04"},
        headers=w.owner.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["bill_rate"] is None and response.json()["rate_unit"] is None


def test_the_placement_can_be_changed_later(client, placed_ready, admin_engine):
    w, sub = placed_ready
    set_status(client, w.owner, sub, status="placed", placement=PLACEMENT)
    changed = client.put(
        f"{API}/submissions/{sub}/placement",
        json={"start_date": "2030-03-11", "bill_rate": "100", "rate_unit": "hour"},
        headers=w.owner.headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["start_date"] == "2030-03-11" and changed.json()["end_date"] is None
    assert rows(admin_engine, "SELECT count(*) n FROM placements")[0]["n"] == 1
    assert "placement.updated" in actions(admin_engine, w.owner.agency_id)


def test_placing_again_after_a_cancellation_puts_it_back_on(client, placed_ready):
    w, sub = placed_ready
    set_status(client, w.owner, sub, status="placed", placement=PLACEMENT)
    url = f"{API}/submissions/{sub}/placement"
    cancelled = client.put(url, json={**PLACEMENT, "status": "cancelled"}, headers=w.owner.headers)
    assert cancelled.json()["status"] == "cancelled"
    again = client.put(url, json=PLACEMENT, headers=w.owner.headers)
    assert again.json()["status"] == "scheduled"
    active = client.put(url, json={**PLACEMENT, "status": "active"}, headers=w.owner.headers)
    assert client.put(url, json=PLACEMENT, headers=w.owner.headers).json()["status"] == "active"
    assert active.status_code == 200


def test_bad_placements_are_refused(client, placed_ready):
    w, sub = placed_ready
    assert (
        "start date goes with the placed status"
        in set_status(client, w.owner, sub, expect=400, status="interview", placement=PLACEMENT)[
            "detail"
        ]
    )
    set_status(client, w.owner, sub, expect=400, status="placed",
               placement=PLACEMENT | {"end_date": "2030-01-01"})  # fmt: skip
    set_status(client, w.owner, sub, expect=422, status="placed",
               placement=PLACEMENT | {"bill_rate": "-5"})  # fmt: skip
    assert placement(client, w.owner, sub) is None
    # A refused placement leaves the status where it was.
    shown = client.get(f"{API}/submissions/{sub}", headers=w.owner.headers).json()
    assert shown["status"] == "applied"
    not_placed = client.put(
        f"{API}/submissions/{sub}/placement", json=PLACEMENT, headers=w.owner.headers
    )
    assert not_placed.status_code == 400  # applied, not placed


def test_the_submittal_status_endpoint_takes_the_placement_too(client, smtp, admin_engine):  # noqa: F811
    owner = signup(client)
    company = client_company(client, owner)
    job = client_job(client, owner, company["id"])
    pack = make(client, owner, job["id"], candidate(owner), rate_submitted="95")
    call(
        client,
        owner,
        "POST",
        f"/{pack['id']}/approve",
        delivery="download",
        version=pack["version"],
    )
    placed = call(
        client, owner, "POST", f"/{pack['id']}/status", status="placed", placement=PLACEMENT
    )
    assert placed["client_status"] == "placed"
    assert placement(client, owner, pack["id"])["start_date"] == "2030-03-04"
    assert "placement.recorded" in actions(admin_engine, owner.agency_id)


def test_bench_sales_cant_reach_a_client_jobs_placement(client, placed_ready):
    w, sub = placed_ready
    bea = invite_and_accept(client, w.owner, role="bench_sales", name="Bea Bench")
    assert client.get(f"{API}/submissions/{sub}/placement", headers=bea.headers).status_code == 403
    put = client.put(f"{API}/submissions/{sub}/placement", json=PLACEMENT, headers=bea.headers)
    assert put.status_code == 403


def test_a_second_placement_for_the_same_submission_updates_it(client, placed_ready, admin_engine):
    w, sub = placed_ready
    set_status(client, w.owner, sub, status="placed", placement=PLACEMENT)
    set_status(client, w.owner, sub, status="interview")  # a correction: back along the path
    set_status(
        client, w.owner, sub, status="placed", placement=PLACEMENT | {"start_date": "2030-04-01"}
    )
    assert rows(admin_engine, "SELECT count(*) n FROM placements")[0]["n"] == 1
    assert placement(client, w.owner, sub)["start_date"] == "2030-04-01"
