"""The CSV of every table on the page: the same numbers as the screen, and nothing cut off."""

import csv
import io
from datetime import timedelta

import pytest

from tests.modules.analytics.helpers import FIRST, LAST, MONDAY, at
from tests.support import API, execute_as_owner

RANGE = {"from": FIRST.isoformat(), "to": LAST.isoformat()}
W2, W3 = ((MONDAY + timedelta(days=7 * n)).isoformat() for n in (1, 2))
FUNNEL_HEAD = [
    "Stage",
    "Candidate and job pairs with an event in the range",
    "Ratio to the stage before, percent",
]
TTS_HEAD = [
    "Week starting (Monday)",
    "Submittals sent that have a time to submit",
    "Median minutes",
]
RATE_HEAD = ["Contacted", "Replied", "Response rate percent"]
WORK_HEAD = [
    "Person",
    "Messages queued",
    "Matches reviewed",
    "Submittals made",
    "Submittals approved",
]
STAGES = ["Matched", "Contacted", "Replied", "Screened", "Submitted", "Interview", "Start"]

# Every table of the agency page for the whole dataset (the hand counts are in test_numbers.py).
AGENCY = {
    "funnel": [
        FUNNEL_HEAD,
        ["Matched", "13", ""],
        ["Contacted", "12", "92.3"],
        ["Replied", "7", "58.3"],
        ["Screened", "4", "57.1"],
        ["Submitted", "8", "200.0"],
        ["Interview", "3", "37.5"],
        ["Start", "1", "33.3"],
    ],
    "time_to_submit": [
        TTS_HEAD,
        [MONDAY.isoformat(), "5", "1440.0"],
        [W2, "2", "645.0"],
        [W3, "1", "11580.0"],
        ["All weeks", "8", "1350.0"],
    ],
    "submittals_by_recruiter": [
        ["Recruiter", MONDAY.isoformat(), W2, W3, "Total"],
        ["Riley Recruiter", "3", "1", "1", "5"],
        ["Sam Scout", "1", "1", "0", "2"],
        ["Unassigned", "1", "0", "0", "1"],
        ["Olivia Owner", "0", "0", "0", "0"],
    ],
    "response_by_channel": [
        ["Channel", "Channel", *RATE_HEAD],
        ["Text message", "sms", "8", "5", "62.5"],
        ["Email", "email", "4", "2", "50.0"],
    ],
    "response_by_template": [
        ["Template", "Channel", *RATE_HEAD],
        ["T1", "sms", "6", "4", "66.7"],
        ["T2", "email", "4", "2", "50.0"],
        ["T3", "sms", "2", "0", "0.0"],
        ["No template", "sms", "1", "1", "100.0"],
    ],
    "work_done": [
        WORK_HEAD,
        ["Riley Recruiter", "7", "3", "3", "2"],
        ["Sam Scout", "1", "2", "1", "0"],
    ],
}
# Riley's own tables. Columns that move with the clock (received, hours open) are checked apart.
MINE = {
    "queue_submittals": [["Candidate", "Job", "Client"], ["c10", "Job J5", "Acme"]],
    "queue_replies": [
        ["Candidate", "Channel", "Job", "Reading"],
        ["c10", "sms", "Job J5", "interested"],
    ],
    "queue_matches": [
        ["Job", "Client", "Matches to review", "Best score"],
        ["Job J1", "Acme", "2", "80"],
        ["Job J3", "Beta", "2", "90"],
        ["Job J5", "Acme", "2", "88"],
    ],
    "funnel": [
        FUNNEL_HEAD,
        ["Matched", "9", ""],
        ["Contacted", "9", "100.0"],
        ["Replied", "6", "66.7"],
        ["Screened", "3", "50.0"],
        ["Submitted", "5", "166.7"],
        ["Interview", "3", "60.0"],
        ["Start", "1", "33.3"],
    ],
    "time_to_submit": [
        TTS_HEAD,
        [MONDAY.isoformat(), "3", "1440.0"],
        [W2, "1", "30.0"],
        [W3, "1", "11580.0"],
        ["All weeks", "5", "1440.0"],
    ],
    "response_by_channel": [
        ["Channel", "Channel", *RATE_HEAD],
        ["Text message", "sms", "7", "4", "57.1"],
        ["Email", "email", "3", "2", "66.7"],
    ],
    "work_done": [WORK_HEAD, ["Riley Recruiter", "7", "3", "3", "2"]],
}
# Job, client, status, [received], [hours open], then the seven stages, to review, waiting.
MY_JOBS = [
    ["Job J1", "Acme", "active", "5", "5", "3", "1", "4", "2", "1", "2", "0"],
    ["Job J3", "Beta", "active", "3", "3", "2", "2", "2", "1", "1", "2", "0"],
    ["Job J5", "Acme", "active", "2", "2", "2", "1", "0", "0", "0", "2", "1"],
]


def table(response) -> list[list[str]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    return list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))


def fetch(client, account, **params):
    return client.get(f"{API}/analytics/export.csv", params=RANGE | params, headers=account.headers)


@pytest.mark.parametrize("name", AGENCY)
def test_the_agency_tables_carry_the_numbers_on_the_page(client, owner, data, name):
    response = fetch(client, owner, table=name)

    assert table(response) == AGENCY[name]
    assert (
        f"analytics-agency-{name.replace('_', '-')}-{FIRST}-to-{LAST}.csv"
        in (response.headers["content-disposition"])
    )


@pytest.mark.parametrize("name", MINE)
def test_the_recruiter_tables_carry_the_numbers_on_the_page(client, riley, data, name):
    rows = table(fetch(client, riley, table=name, view="me"))

    wanted = MINE[name]
    if name in ("queue_submittals", "queue_replies"):
        # The time column is last: drop it, and check it is the date the row waited since.
        assert [row[:-1] for row in rows] == wanted
        assert all(row[-1] for row in rows[1:])
    else:
        assert rows == wanted


def test_the_jobs_with_no_submittal_table(client, owner, data):
    rows = table(fetch(client, owner, table="jobs_without_submittal"))

    assert rows[0] == [
        "Job", "Client", "Recruiter", "Status", "Received", "Hours open", "Waiting approval",
    ]  # fmt: skip
    # Oldest first: J9 (a draft Sam never touched), then J5, whose one submittal is pending.
    assert [(r[0], r[1], r[2], r[3], r[6]) for r in rows[1:]] == [
        ("Job J9", "Acme", "Sam Scout", "draft", "0"),
        ("Job J5", "Acme", "Riley Recruiter", "active", "1"),
    ]
    assert rows[1][4].startswith(at(3).date().isoformat())
    assert rows[2][4].startswith(at(15).date().isoformat())
    assert int(rows[1][5]) > int(rows[2][5]) >= 24


def test_the_my_jobs_table(client, riley, data):
    rows = table(fetch(client, riley, table="my_jobs", view="me"))

    assert rows[0] == [
        "Job", "Client", "Status", "Received", "Hours open", *STAGES,
        "Matches to review", "Waiting approval",
    ]  # fmt: skip
    # Received and Hours open move with the clock; everything else is fixed.
    assert [r[:3] + r[5:] for r in rows[1:]] == MY_JOBS
    assert rows[1][3].startswith(at(0).date().isoformat())


def test_a_long_list_is_cut_on_the_page_but_not_in_the_csv(client, owner, admin_engine):
    """230 open jobs nobody submitted to: the page shows 100 alerts and 200 of my jobs, and
    says how many there are; the CSV has every one."""
    execute_as_owner(
        admin_engine,
        "INSERT INTO job_orders (id, agency_id, kind, title, status, source, owner_user_id,"
        " received_at)"
        " SELECT gen_random_uuid(), :a, 'client_job_order', 'Bulk ' || n, 'active', 'manual', :u,"
        " now() - interval '3 days' - make_interval(mins => n)"
        " FROM generate_series(1, 230) n",
        a=owner.agency_id,
        u=owner.user_id,
    )

    page = client.get(f"{API}/analytics/dashboard", params=RANGE, headers=owner.headers).json()
    assert page["jobs_without_submittal"]["total"] == 230
    assert len(page["jobs_without_submittal"]["items"]) == 100
    mine = client.get(f"{API}/analytics/me", params=RANGE, headers=owner.headers).json()
    assert len(mine["jobs"]) == 200

    assert len(table(fetch(client, owner, table="jobs_without_submittal"))) == 231
    assert len(table(fetch(client, owner, table="my_jobs", view="me"))) == 231
    # The oldest first, so the CSV's last row is the newest of the 230.
    assert table(fetch(client, owner, table="jobs_without_submittal"))[-1][0] == "Bulk 1"
