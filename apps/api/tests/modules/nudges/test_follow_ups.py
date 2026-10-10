"""Done-when (rule 4 and the list): a submittal with no news in 48 hours becomes a task for the
recruiter and is never sent to the client; tasks can be dismissed, snoozed and finished."""

from datetime import timedelta

from tests.modules.nudges.helpers import (
    client_submission,
    run,
    set_rule,
    steps,
    tasks,
    world,
)
from tests.modules.outreach.helpers import rows
from tests.support import API, actions, execute_as_owner, invite_and_accept

H = timedelta(hours=1)


def sent_to_client(client, w, clock):
    return client_submission(w.owner, w.candidate_id, w.job["id"], clock)


def listing(client, account, **params):
    response = client.get(f"{API}/follow-ups", params=params, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_no_news_in_48_hours_becomes_a_task_for_the_recruiter(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    sub = sent_to_client(client, w, clock)
    assert not run(w.owner, clock, 47 * H)
    assert run(w.owner, clock, 2 * H) == {"fired": 1}

    (task,) = tasks(admin_engine, w.owner)
    assert task["kind"] == "client_followup" and task["status"] == "open"
    assert str(task["submission_id"]) == sub and str(task["assigned_user_id"]) == w.owner.user_id
    assert "No news from the client in 2 days" in task["reason"]
    # Never sent to the client, or anyone else.
    assert sent.sms == [] and sent.email == []
    assert not run(w.owner, clock, 5 * H)  # once
    assert len(tasks(admin_engine, w.owner)) == 1

    body = listing(client, w.owner)
    assert body["count"] == 1 and [t["id"] for t in body["tasks"]] == [str(task["id"])]
    assert body["tasks"][0]["candidate"]["full_name"] == "Casey0 Tester"
    assert [(f["trigger"], f["status"]) for f in body["fired_today"]] == [
        ("client_followup", "fired")
    ]
    count = client.get(f"{API}/follow-ups/count", headers=w.owner.headers).json()
    assert count == {"count": 1}
    candidate_log = client.get(
        f"{API}/candidates/{w.candidate_id}/activity", headers=w.owner.headers
    ).json()["items"]
    assert {"follow_up.created", "nudge.fired"} <= {a["action"] for a in candidate_log}


def test_the_delay_is_the_rules_to_set(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    set_rule(client, w.owner, "client_followup", delay_hours=72)
    sent_to_client(client, w, clock)
    assert not run(w.owner, clock, 60 * H)
    assert run(w.owner, clock, 13 * H) == {"fired": 1}


def test_a_status_change_closes_the_task_and_ends_the_reminders(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    sub = sent_to_client(client, w, clock)
    run(w.owner, clock, 49 * H)
    moved = client.post(
        f"{API}/submissions/{sub}/status", json={"status": "interview"}, headers=w.owner.headers
    )
    assert moved.status_code == 200, moved.text
    run(w.owner, clock, 1 * H)
    (task,) = tasks(admin_engine, w.owner)
    assert (task["status"], task["resolution"]) == ("done", "status_changed")
    assert not run(w.owner, clock, 200 * H)
    assert listing(client, w.owner)["count"] == 0


def test_a_closed_job_cancels_the_reminder(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    sent_to_client(client, w, clock)
    client.patch(f"{API}/jobs/{w.job['id']}", json={"status": "filled"}, headers=w.owner.headers)
    assert run(w.owner, clock, 49 * H) == {"cancelled": 1}
    assert tasks(admin_engine, w.owner) == []
    assert steps(admin_engine, w.owner)[0]["reason"] == "job_closed"


def test_done_restarts_the_follow_up_clock_and_the_next_reminder_counts_from_it(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    sub = sent_to_client(client, w, clock)
    run(w.owner, clock, 49 * H)
    (task,) = tasks(admin_engine, w.owner)
    done = client.post(
        f"{API}/follow-ups/{task['id']}/done",
        json={"note": "Emailed Priya"},
        headers=w.owner.headers,
    )
    assert done.status_code == 204, done.text
    marked = rows(admin_engine, "SELECT followed_up_at FROM submissions WHERE id = :i", i=sub)[0][
        "followed_up_at"
    ]
    assert marked is not None
    assert "submission.followed_up" in actions(admin_engine, w.owner.agency_id)
    assert not run(w.owner, clock, 47 * H)
    assert run(w.owner, clock, 2 * H) == {"fired": 1}  # 48 hours after they followed up
    assert [t["status"] for t in tasks(admin_engine, w.owner)] == ["done", "open"]


def test_dismiss_and_snooze(client, sent, clock, admin_engine):
    w = world(client, admin_engine, contacted=False)
    sent_to_client(client, w, clock)
    run(w.owner, clock, 49 * H)
    (task,) = tasks(admin_engine, w.owner)
    base = f"{API}/follow-ups/{task['id']}"

    snoozed = client.post(f"{base}/snooze", json={"hours": 24}, headers=w.owner.headers)
    assert snoozed.status_code == 204
    body = listing(client, w.owner)
    assert body["count"] == 0 and body["tasks"][0]["snoozed_until"] is not None
    clock.now += 25 * H
    assert client.get(f"{API}/follow-ups/count", headers=w.owner.headers).json() == {"count": 1}

    dismissed = client.post(f"{base}/dismiss", headers=w.owner.headers)
    assert dismissed.status_code == 204
    assert listing(client, w.owner)["tasks"] == []
    assert tasks(admin_engine, w.owner)[0]["resolution"] == "dismissed"
    again = client.post(f"{base}/dismiss", headers=w.owner.headers)
    assert again.status_code == 404
    log = actions(admin_engine, w.owner.agency_id)
    assert "follow_up.snoozed" in log and "follow_up.dismissed" in log


def test_a_dismissed_reminder_comes_back_after_the_gap_if_there_is_still_no_news(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    sent_to_client(client, w, clock)
    run(w.owner, clock, 49 * H)
    (task,) = tasks(admin_engine, w.owner)
    client.post(f"{API}/follow-ups/{task['id']}/dismiss", headers=w.owner.headers)
    assert not run(w.owner, clock, 40 * H)
    assert run(w.owner, clock, 9 * H) == {"fired": 1}


def test_recruiters_see_their_own_and_unassigned_tasks_admins_see_all(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine, contacted=False)
    sent_to_client(client, w, clock)
    run(w.owner, clock, 49 * H)
    (task,) = tasks(admin_engine, w.owner)
    riley = invite_and_accept(client, w.owner)

    assert listing(client, riley)["tasks"] == []
    assert len(listing(client, w.owner)["tasks"]) == 1
    assert len(listing(client, w.owner, scope="all")["tasks"]) == 1
    assert listing(client, riley, scope="all")["tasks"] == []  # recruiters only see theirs
    refused = client.post(f"{API}/follow-ups/{task['id']}/dismiss", headers=riley.headers)
    assert refused.status_code == 403
    execute_as_owner(
        admin_engine, "UPDATE follow_ups SET assigned_user_id = NULL WHERE id = :i", i=task["id"]
    )
    assert len(listing(client, riley)["tasks"]) == 1  # unassigned ones are everybody's
    assert (
        client.post(f"{API}/follow-ups/{task['id']}/dismiss", headers=riley.headers).status_code
        == 204
    )
