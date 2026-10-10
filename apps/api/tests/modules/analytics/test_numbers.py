"""C7 Done-when 1: the dashboard's numbers match a manual count. tests/modules/analytics/helpers.py
builds a known dataset (three recruiters, two clients, nine job orders, two channels, three
templates, every submittal status); each expected value below is counted by hand from it and the
comments show how."""

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.modules.analytics.helpers import FIRST, LAST, MONDAY, at
from tests.support import API, execute_as_owner


def dashboard(client, account, **params) -> dict:
    query = {"from": FIRST.isoformat(), "to": LAST.isoformat()} | {
        key: value for key, value in params.items() if value is not None
    }
    response = client.get(f"{API}/analytics/dashboard", params=query, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def counts(body: dict) -> dict[str, int]:
    return {stage["key"]: stage["count"] for stage in body["funnel"]}


def test_the_funnel_matches_a_hand_count(client, owner, data):
    body = dashboard(client, owner)

    # Matched 13: J1 c1-c4, J2 c5 c6, J3 c1 c7 c8, J4 c9, J5 c10 c11, J8 c12. Left out: J1 c12
    # (matched before the range) and R1 c1 (a requirement, Bench Sales').
    # Contacted 12: texts or emails sent in the range as 11 pairs (c1 and c2 on J1 twice count
    # once; a blocked, a failed, a reply-kind and a requirement message don't count) plus c6 on
    # J2, whom the recruiter called.
    # Replied 7: (c1,J1) (c3,J1) (c4,J1) (c5,J2) (c7,J3) (c8,J3) (c10,J5). (c11,J5) replied after
    # the range; a reply about no job and one from nobody are left out.
    # Screened 4: completed screens in the range; c3's was knocked out and c8's is older.
    # Submitted 8: S1 S2 S3 S4 S5 S6 S8 S11 (S8 was withdrawn after it went out; the pending
    # one, the requirement's and the one sent before the range don't count).
    # Interview 3: S1 S2 S4 (S5's was after the range). Start 1: S1 (S4's was after the range).
    assert counts(body) == {
        "matched": 13,
        "contacted": 12,
        "replied": 7,
        "screened": 4,
        "submitted": 8,
        "interview": 3,
        "start": 1,
    }
    steps = [stage["of_previous"] for stage in body["funnel"]]
    assert steps == [None, 0.923, 0.583, 0.571, 2.0, 0.375, 0.333]


def test_time_to_submit_matches_a_hand_count(client, owner, data):
    tts = dashboard(client, owner)["time_to_submit"]

    # Hours from the job's arrival to the send: S1 1h, S2 24h, S3 27h, S4 30 min, S5 21h, S6 1h,
    # S8 48h, S11 8 days 1h = 1800 3600 3600 75600 86400 97200 172800 694800 seconds.
    assert tts["count"] == 8
    assert tts["median_seconds"] == (75600 + 86400) / 2
    assert tts["average_seconds"] == 141975.0
    assert (tts["fastest_seconds"], tts["slowest_seconds"]) == (1800, 694800)
    assert tts["within_30_minutes"] == 1
    # Week 1: S1 S2 S3 S6 S8 (median 86400); week 2: S4 S5 (median 38700); week 3: S11.
    assert [(w["week"], w["submittals"], w["median_seconds"]) for w in tts["weekly"]] == [
        (MONDAY.isoformat(), 5, 86400.0),
        ((MONDAY + timedelta(days=7)).isoformat(), 2, 38700.0),
        ((MONDAY + timedelta(days=14)).isoformat(), 1, 694800.0),
    ]


def test_submittals_per_recruiter_per_week(client, owner, data):
    grid = dashboard(client, owner)["submittals_by_recruiter"]

    assert grid["weeks"] == [(MONDAY + timedelta(days=7 * n)).isoformat() for n in range(3)]
    # By the job's owner. Riley: week 1 S1 S2 S8, week 2 S4, week 3 S11. Sam: S3 then S5.
    # Unassigned: S6 (a job with no owner). Olivia owns no job and is listed with zeros.
    assert [(row["name"], row["weeks"], row["total"]) for row in grid["rows"]] == [
        ("Riley Recruiter", [3, 1, 1], 5),
        ("Sam Scout", [1, 1, 0], 2),
        ("Unassigned", [1, 0, 0], 1),
        ("Olivia Owner", [0, 0, 0], 0),
    ]


def test_response_rate_by_channel_and_template(client, owner, data):
    body = dashboard(client, owner)

    # Texts, as (candidate, job) pairs: c1J1 c2J1 c4J1 c5J2 c1J3 c8J3 c10J5 c11J5 = 8, and the
    # ones that answered by text after the first send: c1J1 c5J2 c8J3 c10J5 c11J5 = 5 (c4
    # answered on email, c2 wrote about no job). Emails: c1J1 c3J1 c7J3 c9J4 = 4, answered: c3J1
    # c7J3 = 2.
    assert [
        (r["key"], r["contacted"], r["replied"], r["rate"]) for r in body["response_by_channel"]
    ] == [
        ("sms", 8, 5, 0.625),
        ("email", 4, 2, 0.5),
    ]
    # T1 (text): c1J1 c2J1 c5J2 c1J3 c8J3 c10J5 = 6, answered 4. T2 (email): 4, answered 2.
    # T3 (text): c2J1 c4J1 = 2, answered 0. No template: c11J5 = 1, answered 1.
    assert [
        (r["label"], r["channel"], r["contacted"], r["replied"])
        for r in body["response_by_template"]
    ] == [
        ("T1", "sms", 6, 4),
        ("T2", "email", 4, 2),
        ("T3", "sms", 2, 0),
        ("No template", "sms", 1, 1),
    ]


def test_jobs_with_no_submittal_after_24_hours(client, owner, data):
    alert = dashboard(client, owner)["jobs_without_submittal"]

    # Open jobs with no submittal sent: J9 (a draft nobody touched) and J5 (only a pending one).
    # J6 arrived 2 hours ago, J7 is closed, J8 has S6, the requirement R1 is Bench Sales'.
    assert alert["total"] == 2
    first, second = alert["items"]
    assert (first["title"], first["status"], first["owner"], first["pending_submittals"]) == (
        "Job J9", "draft", "Sam Scout", 0,
    )  # fmt: skip
    assert (second["title"], second["client"], second["owner"], second["pending_submittals"]) == (
        "Job J5", "Acme", "Riley Recruiter", 1,
    )  # fmt: skip
    assert first["hours_open"] > second["hours_open"] >= 24


def test_the_alert_list_ignores_the_date_range(client, owner, data):
    # A one-day range that holds none of the jobs: the list is what is true now.
    body = dashboard(client, owner, **{"from": FIRST.isoformat(), "to": FIRST.isoformat()})
    assert body["jobs_without_submittal"]["total"] == 2


def test_work_done_counts_each_persons_logged_actions(client, owner, data):
    rows = dashboard(client, owner)["work_done"]

    # Riley: 5 + 2 messages queued, 2 shortlisted + 1 rejected, 3 submittals made, 2 approved.
    # Sam: 1 message, 2 matches contacted (c6 on J2, c9 on J4), 1 submittal regenerated. Out: an
    # action before the range, one on the requirement, one by the system, one of another kind
    # (job.updated).
    assert [
        (
            r["name"],
            r["messages"],
            r["matches_reviewed"],
            r["submittals_made"],
            r["submittals_approved"],
            r["total"],
        )
        for r in rows
    ] == [("Riley Recruiter", 7, 3, 3, 2, 15), ("Sam Scout", 1, 2, 1, 0, 4)]


WEEK_ONE = (MONDAY + timedelta(days=6)).isoformat()


@pytest.mark.parametrize(
    ("filters", "expected"),
    [
        # Beta is J3 and J4. Matched c1 c7 c8 + c9; contacted the same four; replied c7 c8;
        # screened c7; submitted S4 S5 S11; interview S4; start none.
        (lambda d: {"client_id": d.id["Beta"]}, [4, 4, 2, 1, 3, 1, 0]),
        # Riley owns J1 J3 J5: matched 4+3+2; contacted 4+3+2; replied c1 c3 c4 | c7 c8 | c10;
        # screened c1 | c7 | c10; submitted S1 S2 S8 | S4 S11; interview S1 S2 S4; start S1.
        (lambda d: {"recruiter_id": d.riley}, [9, 9, 6, 3, 5, 3, 1]),
        # J1 alone: matched 4, contacted 4, replied c1 c3 c4, screened c1, submitted S1 S2 S8.
        (lambda d: {"job_id": d.id["J1"]}, [4, 4, 3, 1, 3, 2, 1]),
        # Riley's Beta job, J3.
        (lambda d: {"recruiter_id": d.riley, "client_id": d.id["Beta"]}, [3, 3, 2, 1, 2, 1, 0]),
        # Week 1 only: events dated Monday to Sunday of the first week.
        (lambda d: {"to": WEEK_ONE}, [7, 6, 4, 2, 5, 2, 0]),
        # A client and a job that don't go together: nothing.
        (lambda d: {"client_id": d.id["Beta"], "job_id": d.id["J1"]}, [0] * 7),
    ],
)
def test_every_filter_narrows_every_number(client, owner, data, filters, expected):
    body = dashboard(client, owner, **filters(data))

    assert list(counts(body).values()) == expected


def test_filters_reach_the_tables_too(client, owner, data):
    body = dashboard(client, owner, client_id=data.id["Beta"])

    # Beta: S4 S5 S11 only (week 1 has none); Riley's S4 and S11, Sam's S5.
    assert body["time_to_submit"]["count"] == 3
    assert body["time_to_submit"]["median_seconds"] == 75600.0
    rows = {r["name"]: r["weeks"] for r in body["submittals_by_recruiter"]["rows"]}
    assert rows["Riley Recruiter"] == [0, 1, 1] and rows["Sam Scout"] == [0, 1, 0]
    # Texts c1J3 c8J3 (c8 answered), emails c7J3 c9J4 (c7 answered).
    assert [(r["contacted"], r["replied"]) for r in body["response_by_channel"]] == [(2, 1), (2, 1)]
    assert [(r["name"], r["messages"], r["matches_reviewed"]) for r in body["work_done"]] == [
        ("Riley Recruiter", 2, 1),
        ("Sam Scout", 0, 1),
    ]
    # Only Beta's J6 (hours old) and no old unsubmitted Beta job: the list is empty.
    assert body["jobs_without_submittal"]["total"] == 0


def test_the_recruiter_filter_on_the_work_table_is_the_person(client, owner, data):
    body = dashboard(client, owner, recruiter_id=data.sam)

    assert [(r["name"], r["total"]) for r in body["work_done"]] == [("Sam Scout", 4)]
    # ...while the jobs-based numbers follow the job's owner: Sam owns J2, J4, J6, J7, J9.
    assert counts(body)["submitted"] == 2  # S3 and S5
    assert body["jobs_without_submittal"]["total"] == 1  # J9


def test_a_range_picks_whole_utc_days_and_is_limited(client, owner, data):
    two_days = dashboard(client, owner, to=(FIRST + timedelta(days=1)).isoformat())
    assert two_days["range"]["start"] == FIRST.isoformat()
    assert len(two_days["time_to_submit"]["weekly"]) == 1

    for params in (
        {"from": LAST.isoformat(), "to": FIRST.isoformat()},
        {"from": "2020-01-01", "to": "2024-01-01"},
    ):
        response = client.get(f"{API}/analytics/dashboard", params=params, headers=owner.headers)
        assert response.status_code == 400, response.text


def test_the_default_range_is_the_last_30_days(client, owner):
    before = datetime.now(UTC).date()
    body = client.get(f"{API}/analytics/dashboard", headers=owner.headers).json()
    after = datetime.now(UTC).date()

    span = date.fromisoformat(body["range"]["end"]) - date.fromisoformat(body["range"]["start"])
    assert span.days == 29
    assert date.fromisoformat(body["range"]["end"]) in (before, after)


@pytest.mark.parametrize(
    "params",
    [
        {"to": "9999-12-31"},
        {"to": "0001-01-01"},
        {"from": "0001-01-01", "to": "0001-02-01"},
        {"from": "1999-12-31", "to": "2000-01-05"},
        {"from": "2100-12-01", "to": "2101-01-01"},
    ],
)
def test_dates_far_from_today_are_refused_not_a_server_error(client, owner, params):
    for path in ("/dashboard", "/me"):
        response = client.get(f"{API}/analytics{path}", params=params, headers=owner.headers)
        assert response.status_code == 400, response.text
        assert "between 2000 and 2100" in response.json()["detail"]


def test_a_manual_contact_comes_from_the_activity_log_not_the_match_row(
    client, owner, data, admin_engine
):
    # c6 on J2 was called: the match row says contacted, and so does a match.contacted activity.
    assert counts(dashboard(client, owner))["contacted"] == 12
    # Without the activity, the stamp on the match alone is not a contact (every send stamps it).
    execute_as_owner(
        admin_engine,
        "DELETE FROM activities WHERE action = 'match.contacted' AND entity_id = :id",
        id=data.id["m-J2-c6"],
    )
    assert counts(dashboard(client, owner))["contacted"] == 11


def _label(admin_engine, data, candidate: str, job: str, value: str, created=None) -> None:
    extra = " AND created_at = :t" if created else ""
    execute_as_owner(
        admin_engine,
        "UPDATE outreach_messages SET label = :v WHERE direction = 'inbound'"
        f" AND candidate_id = :c AND job_id = :j{extra}",
        v=value,
        c=data.id[candidate],
        j=data.id[job],
        **({"t": created} if created else {}),
    )


def test_opt_outs_and_wrong_numbers_are_not_replies(client, owner, data, admin_engine):
    assert counts(dashboard(client, owner))["replied"] == 7

    _label(admin_engine, data, "c3", "J1", "opt_out")  # the email answer from c3 was a STOP
    _label(admin_engine, data, "c8", "J3", "wrong_number")
    _label(admin_engine, data, "c1", "J1", "opt_out", at(0, 13))  # c1's first text; the second,
    _label(admin_engine, data, "c1", "J1", "interested", at(0, 14))  # read as interested, stays
    _label(admin_engine, data, "c10", "J5", "question")  # any other reading is an answer

    after = dashboard(client, owner)
    # c3J1 and c8J3 are gone; c1J1 stays through its second text.
    assert counts(after)["replied"] == 5
    # Texts: c1J1 c5J2 c10J5 c11J5 answered (c8J3 is not); emails: c7J3 only (c3J1 is not).
    assert [(r["contacted"], r["replied"], r["rate"]) for r in after["response_by_channel"]] == [
        (8, 4, 0.5),
        (4, 1, 0.25),
    ]


def test_a_sent_submittal_without_a_clock_counts_as_submitted_but_not_in_the_median(
    client, owner, data, admin_engine
):
    before = dashboard(client, owner)

    execute_as_owner(
        admin_engine,
        "INSERT INTO submissions (id, agency_id, candidate_id, job_id, method, status, applied_at,"
        " applied_by_user_id, applied_via, status_changed_at)"
        " VALUES (gen_random_uuid(), :a, :c, :j, 'email', 'applied', :t, :u, 'portal', :t)",
        a=owner.agency_id,
        c=data.id["c6"],
        j=data.id["J2"],
        t=at(3),
        u=data.sam,
    )
    after = dashboard(client, owner)

    assert counts(after)["submitted"] == counts(before)["submitted"] + 1
    assert after["time_to_submit"] == before["time_to_submit"]  # still the 8 with a clock
    rows = {r["name"]: r["total"] for r in after["submittals_by_recruiter"]["rows"]}
    assert rows["Sam Scout"] == 3  # S3 and S5, and the new one on his job J2


def test_a_job_with_no_owner_credits_whoever_made_the_submittal(client, owner, data, admin_engine):
    # S6 went out on J8, which has no owner: "Unassigned" until we know who made it.
    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET created_by_user_id = :u WHERE id = :id",
        u=data.sam,
        id=data.submission_ids["S6"],
    )

    rows = {
        row["name"]: row["weeks"]
        for row in dashboard(client, owner)["submittals_by_recruiter"]["rows"]
    }

    assert "Unassigned" not in rows
    assert rows["Sam Scout"] == [2, 1, 0]  # S3 and S6 in week 1, S5 in week 2
