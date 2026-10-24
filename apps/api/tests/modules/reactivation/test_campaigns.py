"""Reactivation campaigns: who gets a text, the candidate's availability link, and stop requests."""

from datetime import datetime

import pytest

from app.modules.reactivation.service import months_ago
from tests.modules.outreach.helpers import candidates, matched_job, phone_of, ready, rows
from tests.support import API, execute_as_owner, signup


@pytest.fixture
def owner(client):
    account = signup(client)
    ready(client, account)
    return account


@pytest.fixture
def stale(client, owner, admin_engine):
    """A matched candidate created long enough ago to fall outside a six-month window."""
    (candidate_id,) = candidates(owner, 1)
    matched_job(client, owner)
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET created_at = now() - interval '2 years' WHERE id = :id",
        id=candidate_id,
    )
    return candidate_id


def campaign(client, owner, **body):
    response = client.post(
        f"{API}/reactivation/campaigns",
        json={"name": "Spring check-in"} | body,
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def preview(client, owner, campaign_id):
    response = client.get(
        f"{API}/reactivation/campaigns/{campaign_id}/preview", headers=owner.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def send(client, owner, campaign_id, candidate_ids):
    return client.post(
        f"{API}/reactivation/campaigns/{campaign_id}/send",
        json={"candidate_ids": candidate_ids},
        headers=owner.headers,
    )


def token_of(admin_engine, candidate_id):
    return rows(
        admin_engine,
        "SELECT token FROM reactivation_recipients WHERE candidate_id = :c",
        c=candidate_id,
    )[0]["token"]


def test_months_ago_keeps_the_day_when_the_month_is_short():
    assert months_ago(datetime(2026, 3, 31, 12), 1) == datetime(2026, 2, 28, 12)
    assert months_ago(datetime(2026, 1, 15), 2) == datetime(2025, 11, 15)


def test_a_stale_fit_is_previewed_and_texted_with_a_private_link(
    client, owner, stale, sent, admin_engine
):
    created = campaign(client, owner)
    items = preview(client, owner, created["id"])
    assert [(item["candidate_id"], item["channel"]) for item in items] == [(stale, "sms")]
    assert items[0]["fit_jobs"], "a preview item names the job it fits"

    response = send(client, owner, created["id"], [stale])
    assert response.status_code == 200 and response.json() == {"queued": 1}

    (text,) = sent.sms_to(phone_of(admin_engine, stale))
    assert "/a/" in text.body
    detail = client.get(f"{API}/reactivation/campaigns/{created['id']}", headers=owner.headers)
    assert [r["candidate_id"] for r in detail.json()["recipients"]] == [stale]


def test_a_recently_contacted_candidate_is_not_previewed(client, owner):
    candidates(owner, 1)
    matched_job(client, owner)
    created = campaign(client, owner, months=6)
    assert preview(client, owner, created["id"]) == []


def test_sending_to_the_same_candidate_again_queues_nothing(client, owner, stale, sent):
    created = campaign(client, owner)
    assert send(client, owner, created["id"], [stale]).json() == {"queued": 1}
    assert send(client, owner, created["id"], [stale]).json() == {"queued": 0}
    assert len(sent.sms) == 1


def test_the_link_shows_the_campaign_and_takes_one_answer(client, owner, stale, sent, admin_engine):
    created = campaign(client, owner)
    send(client, owner, created["id"], [stale])
    token = token_of(admin_engine, stale)

    view = client.get(f"{API}/availability/{token}")
    assert view.status_code == 200
    assert view.json()["expired"] is False and view.json()["response"] is None

    answer = client.post(
        f"{API}/availability/{token}",
        json={
            "response": "open",
            "availability": "Contract only",
            "rate_expectation": "80",
            "rate_unit": "hour",
        },
    )
    assert answer.status_code == 200 and answer.json()["response"] == "open"
    saved = rows(admin_engine, "SELECT availability FROM candidates WHERE id = :id", id=stale)
    assert saved[0]["availability"] == "Contract only"

    changed = client.post(f"{API}/availability/{token}", json={"response": "not_looking"})
    assert changed.status_code == 409


def test_stop_is_still_honored_after_the_link_expires(client, owner, stale, sent, admin_engine):
    created = campaign(client, owner)
    send(client, owner, created["id"], [stale])
    token = token_of(admin_engine, stale)
    execute_as_owner(
        admin_engine,
        "UPDATE reactivation_recipients SET expires_at = now() - interval '1 day'"
        " WHERE candidate_id = :c",
        c=stale,
    )

    assert client.get(f"{API}/availability/{token}").json()["expired"] is True
    assert client.post(f"{API}/availability/{token}", json={"response": "open"}).status_code == 409

    stop = client.post(f"{API}/availability/{token}", json={"response": "opted_out"})
    assert stop.status_code == 200 and stop.json()["response"] == "opted_out"
    flags = rows(
        admin_engine,
        "SELECT sms_opt_in, email_opt_out FROM candidates WHERE id = :id",
        id=stale,
    )[0]
    assert flags == {"sms_opt_in": False, "email_opt_out": True}
    assert preview(client, owner, created["id"]) == []


def test_a_closed_campaign_sends_nothing(client, owner, stale, sent):
    created = campaign(client, owner)
    closed = client.post(
        f"{API}/reactivation/campaigns/{created['id']}/close", headers=owner.headers
    )
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    assert send(client, owner, created["id"], [stale]).status_code == 409
    assert sent.sms == []
