"""My day: the recruiter's numbers, the daily target (admins only), and the 48-hour vendor list."""

import pytest

from app.modules.submissions import prepared
from tests.modules.submissions.helpers import applied, apply, bench_consultant, requirement
from tests.support import API, actions, execute_as_owner, invite_and_accept, signup


@pytest.fixture(autouse=True)
def without_preparation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Apply without the BS4 checks, as the submissions tests do: these tests check numbers."""
    monkeypatch.setattr(prepared, "readiness", lambda db, **_: None)
    monkeypatch.setattr(prepared, "_tailored_available", lambda: False)


def my_day(client, account):
    response = client.get(f"{API}/bench/my-day", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def set_target(client, account, value):
    return client.patch(
        f"{API}/bench/my-day/target", json={"target": value}, headers=account.headers
    )


def test_an_empty_day_starts_at_the_default_target(client):
    owner = signup(client)
    day = my_day(client, owner)
    assert day["target"] == 5
    assert day["submitted_today"] == 0
    assert day["new_matches"] == {"count": 0, "high_score": 0, "items": []}
    assert day["waiting_replies"] == {"count": 0, "oldest_at": None, "items": []}
    assert day["quiet_vendors"] == {"count": 0, "items": []}


def test_only_an_admin_sets_the_target_and_it_is_logged(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)

    assert set_target(client, recruiter, 9).status_code == 403

    response = set_target(client, owner, 9)
    assert response.status_code == 200 and response.json()["target"] == 9
    assert my_day(client, recruiter)["target"] == 9
    assert "bench.daily_target_updated" in actions(admin_engine, owner.agency_id)


def test_the_target_is_bounded(client):
    owner = signup(client)
    assert set_target(client, owner, 51).status_code == 422
    assert set_target(client, owner, -1).status_code == 422


def test_a_vendor_quiet_for_two_days_is_listed_and_today_counts_only_today(client, admin_engine):
    owner = signup(client)
    job = requirement(client, owner, location="Remote")
    old = applied(client, owner, job["id"], bench_consultant(owner))
    assert my_day(client, owner)["submitted_today"] == 1

    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET applied_at = now() - interval '3 days',"
        " status_changed_at = now() - interval '3 days' WHERE id = :id",
        id=old["id"],
    )

    day = my_day(client, owner)
    assert day["submitted_today"] == 0
    assert day["quiet_vendors"]["count"] == 1
    assert day["quiet_vendors"]["items"][0]["submission_id"] == old["id"]


def test_a_recent_submission_is_not_quiet(client):
    owner = signup(client)
    job = requirement(client, owner, location="Remote")
    response = apply(client, owner, job["id"], bench_consultant(owner))
    assert response.status_code == 200, response.text
    assert my_day(client, owner)["quiet_vendors"]["count"] == 0
