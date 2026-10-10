"""C7 Done-when 2: the dashboard loads in under 2 seconds with 10K activities.

One agency with 10,000 logged actions and the rows they describe (300 job orders, 3,000
candidates and matches, 5,200 messages, 800 screens, 700 submittals), written in bulk. The page
is the agency dashboard and the recruiter view, each with a 30-day and a full-year range, and
the timings are printed (run with -s). ANALYTICS_SCALE=10 repeats it ten times over for
headroom."""

import os
import statistics
import time
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from tests.support import API, execute_as_owner

SCALE = int(os.environ.get("ANALYTICS_SCALE", "1"))
# The page must load in under 2 s (the median of three loads); one slow load on a busy machine
# is allowed, but not a stall.
LIMIT_SECONDS = 2.0
STALL_SECONDS = 5.0

SETUP = [
    "INSERT INTO clients (id, agency_id, name, name_key)"
    " SELECT gen_random_uuid(), :a, 'Client ' || n, 'client ' || n FROM generate_series(1, 20) n",
    "INSERT INTO message_templates (id, agency_id, name, channel, body)"
    " SELECT gen_random_uuid(), :a, 'Template ' || n,"
    " CASE WHEN n % 2 = 0 THEN 'sms' ELSE 'email' END, 'Hi' FROM generate_series(1, 5) n",
    "INSERT INTO job_orders (id, agency_id, kind, title, status, source, client_id, owner_user_id,"
    " received_at)"
    " SELECT gen_random_uuid(), :a, 'client_job_order', 'Job ' || n,"
    " CASE WHEN n % 10 = 0 THEN 'closed' ELSE 'active' END, 'manual', c.id,"
    " (ARRAY[CAST(:u1 AS uuid), CAST(:u2 AS uuid), CAST(:u3 AS uuid)])[1 + n % 3],"
    " now() - make_interval(hours => (n * 7) % 700)"
    " FROM generate_series(1, 300 * :k) n"
    " JOIN (SELECT id, row_number() OVER (ORDER BY id) rn FROM clients WHERE agency_id = :a) c"
    "   ON c.rn = 1 + n % 20",
    "INSERT INTO match_runs (id, agency_id, job_id, trigger)"
    " SELECT gen_random_uuid(), :a, id, 'manual' FROM job_orders WHERE agency_id = :a",
    "INSERT INTO candidates (id, agency_id, full_name, name_key, source)"
    " SELECT gen_random_uuid(), :a, 'Cand ' || n, 'cand ' || n, 'csv_import'"
    " FROM generate_series(1, 3000 * :k) n",
]
ROWS = {
    "j": "SELECT id, row_number() OVER (ORDER BY id) rn FROM job_orders WHERE agency_id = :a",
    "c": "SELECT id, row_number() OVER (ORDER BY id) rn FROM candidates WHERE agency_id = :a",
    "t": "SELECT id, row_number() OVER (ORDER BY id) rn FROM message_templates"
    " WHERE agency_id = :a",
}
BULK = [
    "INSERT INTO matches (id, agency_id, job_id, candidate_id, run_id, score, scored_by,"
    " rules_score, status, rank, created_at, contacted_at, contact_channel)"
    " SELECT gen_random_uuid(), :a, j.id, c.id, r.id, 50 + n % 50, 'rules', 50, 'new', 1 + n % 40,"
    " now() - make_interval(hours => (n * 3) % 700),"
    " CASE WHEN n % 3 = 0 THEN now() - make_interval(hours => (n * 3) % 600) END,"
    " CASE WHEN n % 3 = 0 THEN 'phone' END"
    " FROM generate_series(1, 3000 * :k) n JOIN j ON j.rn = 1 + n % (300 * :k)"
    " JOIN c ON c.rn = n JOIN match_runs r ON r.job_id = j.id",
    "INSERT INTO outreach_threads (id, agency_id, channel, address, candidate_id, owner_user_id,"
    " needs_reply, last_inbound_at)"
    " SELECT gen_random_uuid(), :a, CASE WHEN n % 2 = 0 THEN 'sms' ELSE 'email' END, 'a' || n,"
    " c.id, CAST(:u1 AS uuid), n % 25 = 0, now()"
    " FROM generate_series(1, 3000 * :k) n JOIN c ON c.rn = n",
]
MESSAGES = [
    # 4,000 texts and emails sent, most with a template.
    "INSERT INTO outreach_messages (id, agency_id, thread_id, candidate_id, job_id, template_id,"
    " channel, direction, kind, status, body, to_address, sent_at, created_at)"
    " SELECT gen_random_uuid(), :a, t.id, c.id, j.id, CASE WHEN n % 7 = 0 THEN NULL ELSE tp.id END,"
    " t.channel, 'outbound', 'outreach', 'sent', 'x', 'x',"
    " now() - make_interval(hours => (n * 5) % 700), now() - make_interval(hours => (n * 5) % 700)"
    " FROM generate_series(1, 4000 * :k) n"
    " JOIN c ON c.rn = 1 + n % (3000 * :k) JOIN j ON j.rn = 1 + n % (300 * :k)"
    " JOIN outreach_threads t ON t.candidate_id = c.id JOIN tp ON tp.rn = 1 + n % 5",
    # 1,200 replies.
    "INSERT INTO outreach_messages (id, agency_id, thread_id, candidate_id, job_id, channel,"
    " direction, kind, status, body, to_address, created_at)"
    " SELECT gen_random_uuid(), :a, t.id, c.id, j.id, t.channel, 'inbound', 'inbound', 'received',"
    " 'Yes', 'x', now() - make_interval(hours => (n * 5) % 650)"
    " FROM generate_series(1, 1200 * :k) n"
    " JOIN c ON c.rn = 1 + (n * 2) % (3000 * :k) JOIN j ON j.rn = 1 + (n * 2) % (300 * :k)"
    " JOIN outreach_threads t ON t.candidate_id = c.id",
    "INSERT INTO prescreens (id, agency_id, job_id, candidate_id, thread_id, status, expires_at,"
    " completed_at)"
    " SELECT gen_random_uuid(), :a, j.id, c.id, t.id, 'completed', now() + interval '30 days',"
    " now() - make_interval(hours => (n * 11) % 700)"
    " FROM generate_series(1, 800 * :k) n"
    " JOIN c ON c.rn = n JOIN j ON j.rn = 1 + n % (300 * :k)"
    " JOIN outreach_threads t ON t.candidate_id = c.id",
    "INSERT INTO submissions (id, agency_id, job_id, candidate_id, method, status, applied_at,"
    " applied_by_user_id, applied_via, time_to_submit_seconds, interviewed_at, placed_at,"
    " status_changed_at)"
    " SELECT gen_random_uuid(), :a, j.id, c.id, 'email',"
    " CASE WHEN n % 30 = 0 THEN 'pending_approval' ELSE 'applied' END,"
    " CASE WHEN n % 30 <> 0 THEN now() - make_interval(hours => (n * 13) % 700) END,"
    " CASE WHEN n % 30 <> 0 THEN CAST(:u1 AS uuid) END,"
    " CASE WHEN n % 30 <> 0 THEN 'portal' END,"
    " CASE WHEN n % 30 <> 0 THEN (n * 997) % 200000 END,"
    " CASE WHEN n % 4 = 0 THEN now() - make_interval(hours => (n * 13) % 300) END,"
    " CASE WHEN n % 20 = 0 THEN now() - make_interval(hours => (n * 13) % 200) END, now()"
    " FROM generate_series(1, 700 * :k) n JOIN c ON c.rn = n JOIN j ON j.rn = 1 + n % (300 * :k)",
    # 10,000 logged actions across 120 days, each pointing at a job in its metadata.
    "INSERT INTO activities (id, agency_id, actor_type, actor_user_id, entity_type, entity_id,"
    " action, metadata, occurred_at)"
    " SELECT gen_random_uuid(), :a, 'user',"
    " (ARRAY[CAST(:u1 AS uuid), CAST(:u2 AS uuid), CAST(:u3 AS uuid)])[1 + n % 3], 'job', j.id,"
    " (ARRAY['outreach_message.queued', 'match.shortlisted', 'match.rejected', 'match.contacted',"
    "        'submittal.created', 'submittal.regenerated', 'submittal.approved', 'job.updated',"
    "        'submission.applied', 'outreach_message.sent'])[1 + n % 10],"
    " jsonb_build_object('job_id', CAST(j.id AS text)),"
    " now() - make_interval(hours => (n * 7) % 2880)"
    " FROM generate_series(1, 10000 * :k) n JOIN j ON j.rn = 1 + n % (300 * :k)",
]


def _bulk(admin_engine, agency: str, users: list[str]) -> None:
    params = {"a": agency, "u1": users[0], "u2": users[1], "u3": users[2], "k": SCALE}
    for statement in SETUP:
        execute_as_owner(admin_engine, statement, **params)
    # The bulk inserts read numbered jobs (j), candidates (c) and templates (tp).
    with_rows = f"WITH j AS ({ROWS['j']}), c AS ({ROWS['c']}), tp AS ({ROWS['t']}) "
    for statement in (*BULK, *MESSAGES):
        execute_as_owner(admin_engine, with_rows + statement, **params)
    execute_as_owner(admin_engine, "ANALYZE")


def _timed(client, account, path: str, **params) -> float:
    started = time.perf_counter()
    response = client.get(f"{API}/analytics{path}", params=params, headers=account.headers)
    elapsed = time.perf_counter() - started
    assert response.status_code == 200, response.text
    return elapsed


@pytest.fixture
def big(client, admin_engine, owner, riley, sam):
    _bulk(admin_engine, owner.agency_id, [riley.user_id, sam.user_id, owner.user_id])
    with admin_engine.connect() as conn:
        activities = conn.execute(
            text("SELECT count(*) FROM activities WHERE agency_id = :a AND entity_type = 'job'"),
            {"a": owner.agency_id},
        ).scalar_one()
    assert activities == 10_000 * SCALE
    return owner


def test_the_dashboard_loads_in_under_2_seconds_with_10k_activities(client, big, riley):
    today = datetime.now(UTC).date()
    year = {"from": (today - timedelta(days=364)).isoformat(), "to": today.isoformat()}
    pages = [
        ("agency dashboard, 30 days", "/dashboard", {}),
        ("agency dashboard, a year", "/dashboard", year),
        ("recruiter view, 30 days", "/me", {"recruiter_id": riley.user_id}),
        ("recruiter view, a year", "/me", {"recruiter_id": riley.user_id} | year),
    ]
    # One call first: the app's first request pays for connections and imports, not the page.
    _timed(client, big, "/dashboard")

    report = []
    for label, path, params in pages:
        runs = [_timed(client, big, path, **params) for _ in range(3)]
        report.append(f"{label}: {', '.join(f'{r:.2f}' for r in runs)} s")
        assert statistics.median(runs) < LIMIT_SECONDS, f"{label} took {runs} s"
        assert max(runs) < STALL_SECONDS, f"{label} stalled: {runs} s"
    body = client.get(f"{API}/analytics/dashboard", headers=big.headers).json()
    counts = {stage["key"]: stage["count"] for stage in body["funnel"]}
    assert all(counts.values()), counts
    print(f"\n10,000 activities x{SCALE}:\n  " + "\n  ".join(report) + f"\n  funnel {counts}")
