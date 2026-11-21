"""Interview lists: the tabs and filters for upcoming, past and needs-scheduling interviews."""

from datetime import timedelta

from tests.modules.outreach.helpers import messages
from tests.modules.scheduling.flows import (
    book_first,
)
from tests.modules.scheduling.helpers import (
    at,
    create_offer,
    sent_submittal,
)
from tests.support import API, execute_as_owner

# --- the lists ------------------------------------


def test_the_lists_filter_by_recruiter_job_candidate_status_and_dates(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    from tests.support import invite_and_accept

    first = book_first(client, owner, sent, admin_engine, [at(scheduling_clock, 3)])
    second = book_first(
        client, owner, sent, admin_engine, [at(scheduling_clock, 5)], name="Sam Solid"
    )
    mine = {"headers": owner.headers}

    def ids(**params):
        response = client.get(f"{API}/interviews", params=params, **mine)
        assert response.status_code == 200, response.text
        return {i["id"] for i in response.json()["items"]}

    assert ids() == {first.interview_id, second.interview_id}
    assert ids(job_id=first.sent.job_id) == {first.interview_id}
    assert ids(candidate_id=second.sent.candidate_id) == {second.interview_id}
    assert ids(recruiter_id=owner.user_id) == {first.interview_id, second.interview_id}
    assert ids(recruiter_id=invite_and_accept(client, owner).user_id) == set()
    day = (scheduling_clock.now + timedelta(days=3)).date().isoformat()
    assert ids(date_from=day, date_to=day) == {first.interview_id}
    assert ids(date_from=(scheduling_clock.now + timedelta(days=4)).date().isoformat()) == {
        second.interview_id
    }
    assert ids(status="completed") == set()
    assert client.get(f"{API}/interviews", params={"view": "nope"}, **mine).status_code == 422
    assert client.get(f"{API}/interviews", params={"limit": 0}, **mine).status_code == 422
    page_two = client.get(f"{API}/interviews", params={"limit": 1, "offset": 1}, **mine).json()
    assert len(page_two["items"]) == 1 and page_two["total"] == 2
    assert page_two["items"][0]["id"] == second.interview_id  # soonest first


def test_needs_scheduling_lists_every_stuck_state(
    client, owner, sent, calendar, scheduling_clock, admin_engine
):
    waiting = sent_submittal(client, owner, name="Wanda Waiting")
    create_offer(client, owner, waiting.submission_id, [at(scheduling_clock, 20)])
    expired = sent_submittal(client, owner, name="Eddie Expired")
    create_offer(client, owner, expired.submission_id, [at(scheduling_clock, 20)])
    execute_as_owner(
        admin_engine,
        "UPDATE interview_offers SET expires_at = now() - interval '1 day'"
        " WHERE submission_id = :s",
        s=expired.submission_id,
    )
    unsent = sent_submittal(
        client, owner, name="Una Unreachable", sms_opt_in=False, email_opt_out=True
    )
    create_offer(client, owner, unsent.submission_id, [at(scheduling_clock, 20)])
    asked = sent_submittal(client, owner, name="Cleo Client")
    client.post(
        f"{API}/submittals/{asked.submission_id}/status",
        json={"status": "interview"},
        headers=owner.headers,
    )
    booked = book_first(
        client, owner, sent, admin_engine, [at(scheduling_clock, 3)], name="Bob Booked"
    )

    items = client.get(f"{API}/interviews/needs-scheduling", headers=owner.headers).json()["items"]

    reasons = {i["candidate"]["full_name"]: i["reason"] for i in items}
    assert reasons == {
        "Wanda Waiting": "awaiting_candidate",
        "Eddie Expired": "offer_expired",
        "Una Unreachable": "link_not_sent",
        "Cleo Client": "no_times",
    }
    assert booked.sent.candidate_id not in [i["candidate"]["id"] for i in items]
    assert next(i for i in items if i["reason"] == "no_times")["offer"] is None
    counts = client.get(f"{API}/interviews", headers=owner.headers).json()["counts"]
    assert counts == {"upcoming": 1, "needs_scheduling": 4, "past": 0}
    only = client.get(
        f"{API}/interviews/needs-scheduling",
        params={"job_id": waiting.job_id},
        headers=owner.headers,
    ).json()["items"]
    assert [i["candidate"]["full_name"] for i in only] == ["Wanda Waiting"]
    assert len(messages(admin_engine, owner.agency_id)) >= 3  # the links went out through outreach
