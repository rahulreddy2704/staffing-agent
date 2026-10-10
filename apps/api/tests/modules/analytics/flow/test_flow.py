"""The dashboard reading what the real code wrote: a job is matched, candidates are texted, one
answers and finishes the pre-screen, one texts STOP, the recruiter replies. No SQL fills the
tables the readers use, apart from moving a message back in time at the end."""

import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from tests.modules.outreach.helpers import (
    candidates,
    contact,
    matched_job,
    phone_of,
    ready,
    text_in,
)
from tests.modules.prescreen.test_flow import STRONG
from tests.support import API, execute_as_owner, signup


def _today() -> dict[str, str]:
    day = datetime.now(UTC).date()
    return {
        "from": (day - timedelta(days=2)).isoformat(),
        "to": (day + timedelta(days=2)).isoformat(),
    }


def _board(client, account, path="/dashboard", **params) -> dict:
    response = client.get(
        f"{API}/analytics{path}", params=_today() | params, headers=account.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def _counts(board: dict) -> dict[str, int]:
    return {stage["key"]: stage["count"] for stage in board["funnel"]}


def test_real_writers_fill_the_funnel(client, sent, clock, admin_engine):
    owner = signup(client)
    ready(client, owner)
    first, second = candidates(owner, 2)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])  # texts both
    text_in(client, phone_of(admin_engine, first), "Yes I'm interested", sid="SM-first")
    text_in(client, phone_of(admin_engine, second), "STOP", sid="SM-second")
    link = re.search(r"/s/([0-9a-f]{32})", sent.sms_to(phone_of(admin_engine, first))[-1].body)
    assert link, "the interested reply should get a pre-screen link"
    for answer in STRONG:
        done = client.post(f"{API}/screens/{link.group(1)}/answers", json={"text": answer})
        assert done.status_code == 200, done.text

    # The outreach clock is fixed at 17:00 UTC while the replies were stamped by the database's own
    # clock: put them a minute after the sends, as a real reply would be.
    execute_as_owner(
        admin_engine,
        "UPDATE outreach_messages SET created_at = :t WHERE direction = 'inbound'",
        t=clock.now + timedelta(minutes=1),
    )
    board = _board(client, owner)

    # Matched and contacted: both candidates. Replied: only the first (a STOP isn't an answer).
    # Screened: the first finished. Nothing was submitted.
    assert _counts(board) == {
        "matched": 2, "contacted": 2, "replied": 1, "screened": 1,
        "submitted": 0, "interview": 0, "start": 0,
    }  # fmt: skip
    by_channel = {row["key"]: row for row in board["response_by_channel"]}
    assert (by_channel["sms"]["contacted"], by_channel["sms"]["replied"]) == (2, 1)
    # What the owner did: two texts and the pre-screen link went out under their name.
    (me,) = board["work_done"]
    assert me["messages"] >= 2 and me["matches_reviewed"] == 0
    # The job has no submittal and is as old as it is: not 24 hours yet, so no alert.
    assert board["jobs_without_submittal"]["total"] == 0
    mine = _board(client, owner, "/me")
    assert [j["title"] for j in mine["jobs"]] == ["Senior Java Developer"]
    assert mine["jobs"][0]["stages"]["screened"] == 1
    assert mine["queue"]["matches"]["total"] == 0  # both were contacted: nothing left to decide


def test_a_reply_or_a_pre_screen_link_is_not_a_contact(client, sent, admin_engine):
    """Every send stamps the match's contacted_at, replies and the link included. The funnel
    counts outreach messages and calls a recruiter logged, so a pair whose only outreach is
    outside the range isn't contacted in it, however recently the recruiter wrote back."""
    owner = signup(client)
    ready(client, owner)
    (candidate_id,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "Yes I'm interested", sid="SM-one")  # the pre-screen link is a reply
    threads = client.get(f"{API}/inbox/threads", headers=owner.headers).json()["items"]
    answered = client.post(
        f"{API}/inbox/threads/{threads[0]['id']}/messages",
        json={"body": "Great, I'll call you tomorrow."},
        headers=owner.headers,
    )
    assert answered.status_code == 201, answered.text
    assert _counts(_board(client, owner))["contacted"] == 1

    # Move the one outreach message to 40 days ago; the link and the reply stay as they are.
    execute_as_owner(
        admin_engine,
        "UPDATE outreach_messages SET sent_at = now() - interval '40 days',"
        " created_at = now() - interval '40 days'"
        " WHERE kind = 'outreach' AND direction = 'outbound'",
    )
    with admin_engine.connect() as conn:
        replies = conn.execute(
            text("SELECT count(*) FROM outreach_messages WHERE kind = 'reply'")
        ).scalar_one()
        stamped = conn.execute(
            text("SELECT contacted_at >= now() - interval '1 day' FROM matches")
        ).scalar_one()
    assert replies == 2  # the pre-screen link and the recruiter's answer
    assert stamped is True  # and the match says it was contacted today

    assert _counts(_board(client, owner))["contacted"] == 0
