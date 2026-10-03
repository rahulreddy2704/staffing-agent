"""The submissions board (BS6): stages and their milestones, follow-up reminders, vendor reply
rates and the CSV export."""

import csv
import io
from datetime import UTC, datetime, timedelta

from tests.modules.submissions.helpers import applied, apply, bench_consultant, requirement
from tests.support import API, execute_as_owner


def _move(client, owner, submission_id: str, status: str) -> dict:
    response = client.post(
        f"{API}/submissions/{submission_id}/status", json={"status": status}, headers=owner.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def _board(client, owner, **params) -> dict:
    response = client.get(f"{API}/submissions", params=params, headers=owner.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_the_board_counts_each_stage_and_stamps_when_it_was_first_reached(client, owner):
    job = requirement(client, owner)
    ravi = bench_consultant(owner)
    asha = bench_consultant(owner, "Asha Rao")
    sent = applied(client, owner, job["id"], ravi)
    apply(client, owner, job["id"], asha)  # ready: prepared, not sent

    interview = _move(client, owner, sent["id"], "interview")
    rejected = _move(client, owner, sent["id"], "rejected")

    assert interview["vendor_responded_at"] and interview["interviewed_at"]
    # A rejection after the interview keeps it: the funnel still counts the interview.
    assert rejected["interviewed_at"] == interview["interviewed_at"]
    assert rejected["placed_at"] is None
    body = _board(client, owner)
    assert body["counts"]["rejected"] == 1 and body["counts"]["ready"] == 1
    assert body["total"] == 2
    assert {item["candidate"]["full_name"] for item in body["items"]} == {"Ravi Kumar", "Asha Rao"}
    assert _board(client, owner, status="ready")["total"] == 1
    assert _board(client, owner, q="asha")["items"][0]["candidate"]["id"] == asha


def test_moving_back_along_the_path_is_a_correction(client, owner):
    job = requirement(client, owner)
    sent = applied(client, owner, job["id"], bench_consultant(owner))

    placed = _move(client, owner, sent["id"], "placed")
    corrected = _move(client, owner, sent["id"], "vendor_ack")

    assert placed["placed_at"] and placed["interviewed_at"]
    assert corrected["placed_at"] is None and corrected["interviewed_at"] is None
    assert corrected["vendor_responded_at"] == placed["vendor_responded_at"]


def test_no_vendor_reply_in_48_hours_asks_for_a_follow_up(client, owner, admin_engine):
    job = requirement(client, owner)
    sent = applied(client, owner, job["id"], bench_consultant(owner))
    assert _board(client, owner)["follow_ups_due"] == 0

    long_ago = datetime.now(UTC) - timedelta(hours=49)
    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET applied_at = :t, status_changed_at = :t WHERE id = :id",
        t=long_ago,
        id=sent["id"],
    )
    due = _board(client, owner, follow_up="true")
    assert due["follow_ups_due"] == 1 and due["items"][0]["follow_up_due"] is True

    response = client.post(
        f"{API}/submissions/{sent['id']}/follow-up",
        json={"note": "Pinged Srikanth"},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["followed_up_at"] is not None
    assert _board(client, owner)["follow_ups_due"] == 0  # the 48 hours start again
    # A vendor reply ends the wait.
    _move(client, owner, sent["id"], "vendor_ack")
    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET followed_up_at = :t WHERE id = :id",
        t=long_ago,
        id=sent["id"],
    )
    assert _board(client, owner)["follow_ups_due"] == 0


def test_only_a_submission_waiting_on_the_vendor_can_be_followed_up(client, owner):
    job = requirement(client, owner)
    ready = apply(client, owner, job["id"], bench_consultant(owner)).json()["submission"]

    response = client.post(
        f"{API}/submissions/{ready['id']}/follow-up", json={}, headers=owner.headers
    )

    assert response.status_code == 400


def test_a_vendors_reply_rate_follows_its_submissions(client, owner):
    job = requirement(client, owner)
    other = requirement(client, owner, end_client="Northwind Bank", title="Java Lead")
    first = applied(client, owner, job["id"], bench_consultant(owner))
    applied(client, owner, other["id"], bench_consultant(owner, "Asha Rao"))
    vendor_id = job["vendor"]["id"]

    def rate() -> str | None:
        response = client.get(f"{API}/vendors/{vendor_id}", headers=owner.headers)
        return response.json()["response_rate"]

    assert rate() == "0.000"
    _move(client, owner, first["id"], "vendor_ack")
    assert rate() == "0.500"


def test_the_csv_lists_the_board_and_neutralizes_formulas(client, owner):
    job = requirement(client, owner)
    applied(client, owner, job["id"], bench_consultant(owner, "=HYPERLINK(evil)"))

    response = client.get(f"{API}/submissions/export.csv", headers=owner.headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:3] == ["Consultant", "Requirement", "End client"]
    assert rows[1][0] == "'=HYPERLINK(evil)"
    assert rows[1][2] == "Harrowgate Financial Services" and rows[1][4] == "applied"


def test_a_correction_back_to_applied_restarts_the_48_hours(client, owner, admin_engine):
    job = requirement(client, owner)
    sent = applied(client, owner, job["id"], bench_consultant(owner))
    long_ago = datetime.now(UTC) - timedelta(days=4)
    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET applied_at = :t, status_changed_at = :t, followed_up_at = :t"
        " WHERE id = :id",
        t=long_ago,
        id=sent["id"],
    )
    _move(client, owner, sent["id"], "interview")

    corrected = _move(client, owner, sent["id"], "applied")

    assert corrected["interviewed_at"] is None and corrected["vendor_responded_at"] is None
    assert _board(client, owner)["follow_ups_due"] == 0


def test_another_agencys_submissions_never_show(client, owner):
    from tests.support import signup

    rival = signup(client, agency_name="Rival Staffing")
    applied(client, rival, requirement(client, rival)["id"], bench_consultant(rival))

    assert _board(client, owner)["total"] == 0
    assert _board(client, rival)["total"] == 1
    response = client.get(f"{API}/submissions/export.csv", headers=owner.headers)
    assert response.content.decode("utf-8-sig").count("\n") == 1  # the header only
