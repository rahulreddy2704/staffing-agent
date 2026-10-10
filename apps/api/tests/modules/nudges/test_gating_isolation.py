"""Recruitment gating, bench sales, and tenant isolation of every table C9 adds."""

import uuid
from datetime import timedelta

import pytest

from app.modules.nudges import engine
from tests.modules.nudges.helpers import (
    client_submission,
    rules,
    run,
    steps,
    tasks,
    world,
)
from tests.modules.outreach.helpers import rows
from tests.support import API, Account, execute_as_owner, invite_and_accept, signup

H = timedelta(hours=1)
GATED = [
    ("GET", "/nudges/rules"),
    ("POST", "/nudges/rules/preview"),
    ("GET", "/follow-ups"),
    ("GET", "/follow-ups/count"),
    ("POST", f"/follow-ups/{uuid.uuid4()}/dismiss"),
    ("POST", f"/follow-ups/{uuid.uuid4()}/snooze"),
    ("POST", f"/follow-ups/{uuid.uuid4()}/done"),
]


def call(client, account: Account, method: str, path: str):
    body = {"trigger": "start_confirm", "body": "x"} if path.endswith("preview") else {"hours": 1}
    return client.request(method, f"{API}{path}", json=body, headers=account.headers)


def test_every_route_needs_recruitment(client, admin_engine):
    owner = signup(client)
    bench = invite_and_accept(client, owner, role="bench_sales", name="Bea Bench")
    for method, path in GATED:
        assert call(client, owner, method, path).status_code != 403, path
        refused = call(client, bench, method, path)
        assert refused.status_code == 403, (path, refused.text)
    switch_off(client, owner)
    for method, path in GATED:
        assert call(client, owner, method, path).status_code == 403, path


def switch_off(client, account: Account) -> None:
    response = client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": False}, headers=account.headers
    )
    assert response.status_code == 200, response.text


def test_nothing_runs_for_an_agency_with_recruitment_off(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    switch_off(client, w.owner)
    assert not run(w.owner, clock, 30 * H)
    assert engine.evaluate(clock.now) == {}
    assert len(sent.sms) == 1 and steps(admin_engine, w.owner) == []


def test_the_beat_visits_every_agency_with_recruitment_on(client, sent, clock, admin_engine):
    a = world(client, admin_engine)
    b = world(client, admin_engine, number="+15125550101")
    off = world(client, admin_engine, number="+15125550102")
    switch_off(client, off.owner)
    clock.now += 30 * H
    assert engine.evaluate(clock.now) == {"fired": 2}
    assert len(steps(admin_engine, a.owner)) == 1 and len(steps(admin_engine, b.owner)) == 1
    assert steps(admin_engine, off.owner) == []


@pytest.fixture
def two(client, sent, clock, admin_engine):
    a = world(client, admin_engine)
    b = world(client, admin_engine, number="+15125550101")
    for w in (a, b):
        client_submission(w.owner, w.candidate_id, w.job["id"], clock)
    clock.now += 49 * H
    assert engine.evaluate(clock.now)
    return a, b


def test_each_agency_has_its_own_rules_steps_and_tasks(client, admin_engine, two):
    a, b = two
    a_rules, b_rules = rules(client, a.owner), rules(client, b.owner)
    assert {r["id"] for r in a_rules.values()}.isdisjoint({r["id"] for r in b_rules.values()})
    for w, other in ((a, b), (b, a)):
        seen = client.get(f"{API}/follow-ups", headers=w.owner.headers).json()
        assert len(seen["tasks"]) == 1 and seen["tasks"][0]["candidate"]["id"] == w.candidate_id
        assert other.candidate_id not in str(seen)
        assert {str(s["candidate_id"]) for s in steps(admin_engine, w.owner)} == {w.candidate_id}


def test_one_agency_cant_act_on_anothers_rules_or_tasks(client, admin_engine, two):
    a, b = two
    (a_task,) = tasks(admin_engine, a.owner)
    b_rule = rules(client, b.owner)["outreach_no_reply"]
    for path, body in (("dismiss", None), ("done", {}), ("snooze", {"hours": 1})):
        response = client.post(
            f"{API}/follow-ups/{a_task['id']}/{path}", json=body, headers=b.owner.headers
        )
        assert response.status_code == 404, path
    edit = client.patch(
        f"{API}/nudges/rules/{rules(client, a.owner)['outreach_no_reply']['id']}",
        json={"enabled": False},
        headers=b.owner.headers,
    )
    assert edit.status_code == 404
    assert rules(client, a.owner)["outreach_no_reply"]["enabled"] is True
    assert b_rule["enabled"] is True
    assert tasks(admin_engine, a.owner)[0]["status"] == "open"


def test_the_app_role_sees_only_its_own_agencys_rows(admin_engine, client, two):
    """Row-level security, below the ORM: a session scoped to one agency can't read another's."""
    from sqlalchemy import text

    from app.core.db import get_engine

    a, b = two
    for table in ("nudge_rules", "nudge_steps", "follow_ups"):
        with get_engine().begin() as conn:
            conn.execute(
                text("SELECT set_config('app.agency_id', :a, true)"), {"a": a.owner.agency_id}
            )
            found = {
                str(r[0]) for r in conn.execute(text(f"SELECT DISTINCT agency_id FROM {table}"))
            }
        assert found == {a.owner.agency_id}, table
    assert rows(admin_engine, "SELECT count(*) n FROM placements")[0]["n"] == 0


def test_a_candidate_of_another_agency_cant_be_referenced(admin_engine, client, two):
    """The composite foreign keys refuse a step that points across agencies."""
    from sqlalchemy.exc import IntegrityError

    a, b = two
    rule = rows(
        admin_engine, "SELECT id FROM nudge_rules WHERE agency_id = :a LIMIT 1", a=a.owner.agency_id
    )[0]["id"]
    with pytest.raises(IntegrityError):
        execute_as_owner(
            admin_engine,
            "INSERT INTO nudge_steps (id, agency_id, rule_id, subject_id, step, candidate_id,"
            " status, due_at, fired_at) VALUES (gen_random_uuid(), :a, :r, gen_random_uuid(), 1,"
            " :c, 'fired', now(), now())",
            a=a.owner.agency_id,
            r=rule,
            c=b.candidate_id,
        )
