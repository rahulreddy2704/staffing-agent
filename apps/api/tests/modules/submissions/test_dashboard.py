"""The bench dashboard (BS6): its numbers against a hand count, its speed, the CSV and the weekly
email."""

import csv
import io
import time
from datetime import UTC, date, datetime, timedelta

import pytest

from app.modules.bench import dashboard, digest
from tests.modules.submissions.helpers import applied, bench_consultant, requirement
from tests.support import API, execute_as_owner

DAY = timedelta(days=1)


def _dashboard(client, owner, days: int = 7) -> dict:
    response = client.get(f"{API}/bench/dashboard", params={"days": days}, headers=owner.headers)
    assert response.status_code == 200, response.text
    return response.json()


def _since(admin_engine, candidate_id: str, days: int) -> None:
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET bench_since = :d WHERE id = :id",
        d=datetime.now(UTC).date() - timedelta(days=days),
        id=candidate_id,
    )


def _sent_ago(admin_engine, submission_id: str, days: float) -> None:
    execute_as_owner(
        admin_engine,
        "UPDATE submissions SET applied_at = :t, status_changed_at = :t WHERE id = :id",
        t=datetime.now(UTC) - timedelta(days=days),
        id=submission_id,
    )


def _bench(client, owner, admin_engine) -> dict[str, str]:
    """Three consultants (4, 10 and 40 days on the bench) and two requirements, one C2C."""
    people = {
        "ravi": bench_consultant(owner),
        "asha": bench_consultant(owner, "Asha Rao"),
        "omar": bench_consultant(owner, "Omar Farouk"),
    }
    for key, days in (("ravi", 4), ("asha", 10), ("omar", 40)):
        _since(admin_engine, people[key], days)
    people["c2c"] = requirement(client, owner)["id"]
    w2 = requirement(client, owner, end_client="Northwind Bank", title="Java Lead")
    execute_as_owner(
        admin_engine, "UPDATE job_orders SET c2c_allowed = false WHERE id = :id", id=w2["id"]
    )
    people["w2"] = w2["id"]
    return people


def test_the_numbers_match_a_hand_count(client, owner, admin_engine, monkeypatch):
    boundary = datetime.now(UTC).replace(hour=23, minute=30, second=0, microsecond=0)

    class UtcClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return boundary if tz else boundary.replace(tzinfo=None)

    class LocalDate(date):
        @classmethod
        def today(cls):
            return (boundary + timedelta(hours=5, minutes=30)).date()

    monkeypatch.setattr(f"{__name__}.datetime", UtcClock)
    monkeypatch.setattr(f"{__name__}.date", LocalDate)
    monkeypatch.setattr(dashboard, "datetime", UtcClock)
    people = _bench(client, owner, admin_engine)
    first = applied(client, owner, people["c2c"], people["ravi"])
    second = applied(client, owner, people["w2"], people["asha"])
    client.post(
        f"{API}/submissions/{first['id']}/status",
        json={"status": "interview"},
        headers=owner.headers,
    )
    _sent_ago(admin_engine, second["id"], 4)  # still in the week, but no news for 4 days

    body = _dashboard(client, owner)

    assert body["on_bench"] == 3
    assert (body["average_days"], body["median_days"], body["longest_days"]) == (18.0, 10.0, 40)
    assert body["aging"] == {"0-15 days": 2, "16-30 days": 0, "31-60 days": 1, "61+ days": 0}
    assert body["submissions"] == 2
    assert body["submissions_per_day"] == round(2 / 7, 2)
    assert body["submissions_per_consultant_per_day"] == round(2 / 7 / 3, 3)
    assert [(r["name"], r["submissions"]) for r in body["by_recruiter"]] == [("Olivia Owner", 2)]
    assert (body["requirements"], body["c2c_requirements"], body["c2c_share"]) == (2, 1, 0.5)
    assert [(r["source"], r["requirements"]) for r in body["by_source"]] == [("Pasted", 2)]
    assert (body["interviews"], body["placements"]) == (1, 0)
    assert body["interview_rate"] == 0.5
    # Omar: 40 days on the bench and nothing sent; Asha's last submission was 4 days ago.
    assert [row["name"] for row in body["quiet"]] == ["Omar Farouk", "Asha Rao"]
    assert body["follow_ups_due"] == 1
    assert [(v["company"], v["sent"], v["responded"]) for v in body["vendors"]] == [
        ("Rivulet Tech Solutions", 2, 1)
    ]
    assert sum(day["submissions"] for day in body["by_day"]) == 2
    assert len(body["by_day"]) == 7


def test_a_longer_period_counts_older_submissions(client, owner, admin_engine):
    people = _bench(client, owner, admin_engine)
    old = applied(client, owner, people["c2c"], people["ravi"])
    _sent_ago(admin_engine, old["id"], 20)

    assert _dashboard(client, owner, 7)["submissions"] == 0
    assert _dashboard(client, owner, 30)["submissions"] == 1


def test_only_7_14_or_30_days(client, owner):
    response = client.get(f"{API}/bench/dashboard", params={"days": 9}, headers=owner.headers)
    assert response.status_code == 422


def test_the_csv_has_a_row_per_consultant(client, owner, admin_engine):
    people = _bench(client, owner, admin_engine)
    applied(client, owner, people["c2c"], people["ravi"])

    response = client.get(f"{API}/bench/dashboard.csv", headers=owner.headers)

    assert response.status_code == 200
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][0] == "Consultant" and len(rows) == 4
    by_name = {row[0]: row for row in rows[1:]}
    assert by_name["Ravi Kumar"][4] == "1" and by_name["Omar Farouk"][3] == "40"


def test_the_dashboard_loads_in_under_2_seconds_on_a_big_bench(client, owner, admin_engine):
    """200 consultants, 2,000 requirements and 3,000 submissions, written in bulk."""
    agency = owner.agency_id
    execute_as_owner(
        admin_engine,
        "INSERT INTO candidates (id, agency_id, full_name, name_key, emails, phones, skills,"
        " source, status, is_bench, bench_status, bench_since)"
        " SELECT gen_random_uuid(), :a, 'Bulk ' || n, 'bulk ' || n, '{}', '{}', '{}',"
        " 'csv_import', 'active', true, 'marketing', current_date - (n % 90)"
        " FROM generate_series(1, 200) n",
        a=agency,
    )
    execute_as_owner(
        admin_engine,
        "INSERT INTO job_orders (id, agency_id, kind, title, status, priority, source,"
        " apply_method, c2c_allowed, received_at)"
        " SELECT gen_random_uuid(), :a, 'external_requirement', 'Role ' || n, 'active',"
        " 'normal', 'inbox', 'email', n % 3 <> 0, now() - make_interval(hours => n % 600)"
        " FROM generate_series(1, 2000) n",
        a=agency,
    )
    execute_as_owner(
        admin_engine,
        "INSERT INTO submissions (id, agency_id, candidate_id, job_id, method, status,"
        " status_changed_at, applied_at, applied_by_user_id, applied_via, vendor_responded_at)"
        " SELECT gen_random_uuid(), :a, c.id, j.id, 'email', 'applied', now(),"
        " now() - make_interval(hours => ((c.rn * 15 + j.rn) % 600)::int), :u, 'portal',"
        " CASE WHEN j.rn % 2 = 0 THEN now() END"
        " FROM (SELECT id, row_number() OVER (ORDER BY id) rn FROM candidates"
        "       WHERE agency_id = :a AND name_key LIKE 'bulk %') c"
        " JOIN (SELECT id, row_number() OVER (ORDER BY id) rn FROM job_orders"
        "       WHERE agency_id = :a LIMIT 15) j ON true",
        a=agency,
        u=owner.user_id,
    )

    started = time.perf_counter()
    body = _dashboard(client, owner, 30)
    elapsed = time.perf_counter() - started

    assert body["on_bench"] == 200 and body["requirements"] == 2000
    assert body["submissions"] == 3000
    assert elapsed < 2, f"{elapsed:.2f} s"
    print(f"\n200 consultants, 2,000 requirements, 3,000 submissions: {elapsed:.2f} s")


@pytest.fixture
def mail(monkeypatch: pytest.MonkeyPatch) -> list:
    sent: list = []

    class _Recorder:
        def send(self, message) -> None:
            sent.append(message)

    monkeypatch.setattr(digest, "get_email_sender", lambda: _Recorder())
    return sent


def test_the_weekly_email_goes_to_the_owners_with_the_weeks_numbers(
    client, owner, admin_engine, mail
):
    people = _bench(client, owner, admin_engine)
    applied(client, owner, people["c2c"], people["ravi"])

    assert digest.send_all() == 1

    assert [message.to for message in mail] == [owner.email]
    assert mail[0].subject == "Your bench, last 7 days: 1 submissions"
    assert "On the bench: 3 consultants" in mail[0].text
    assert "- Omar Farouk (40 days on the bench)" in mail[0].text
    assert "/bench/dashboard" in mail[0].text


def test_an_agency_with_no_bench_gets_no_email(client, owner, mail):
    assert digest.send_all() == 0
    assert mail == []


def test_a_placed_consultants_submissions_dont_inflate_the_bench_rate(client, owner, admin_engine):
    people = _bench(client, owner, admin_engine)
    applied(client, owner, people["c2c"], people["ravi"])
    applied(client, owner, people["w2"], people["asha"])
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET bench_status = 'placed', status = 'placed' WHERE id = :id",
        id=people["asha"],
    )

    body = _dashboard(client, owner)

    assert body["on_bench"] == 2
    assert body["submissions"] == 2  # everything the team sent
    assert body["submissions_per_consultant_per_day"] == round(1 / 7 / 2, 3)


def test_another_agency_stays_out_of_the_numbers(client, owner, admin_engine):
    from tests.support import signup

    rival = signup(client, agency_name="Rival Staffing")
    rival_people = _bench(client, rival, admin_engine)
    applied(client, rival, rival_people["c2c"], rival_people["ravi"])

    body = _dashboard(client, owner)

    assert (body["on_bench"], body["submissions"], body["requirements"]) == (0, 0, 0)
    assert body["vendors"] == [] and body["consultants"] == []


def test_agencies_with_bench_sales_off_get_no_email(client, owner, admin_engine, mail):
    _bench(client, owner, admin_engine)
    execute_as_owner(
        admin_engine,
        "UPDATE agencies SET settings = settings || '{\"bench_sales_enabled\": false}'"
        " WHERE id = :id",
        id=owner.agency_id,
    )

    assert digest.send_all() == 0
    assert mail == []
