"""Who may open which analytics view, the recruiter view's lists, the CSV of every table, and
that another agency never shows up."""

import uuid

from tests.modules.analytics.helpers import FIRST, LAST
from tests.support import API, execute_as_owner, invite_and_accept, signup

RANGE = {"from": FIRST.isoformat(), "to": LAST.isoformat()}


def get(client, account, path: str, **params):
    return client.get(f"{API}/analytics{path}", params=RANGE | params, headers=account.headers)


def calls(client, account) -> list:
    """Every analytics route, once."""
    return [
        get(client, account, "/dashboard"),
        get(client, account, "/me"),
        get(client, account, "/export.csv", table="funnel"),
        get(client, account, "/export.csv", table="my_jobs", view="me"),
    ]


def set_recruitment(client, owner, value: bool) -> None:
    response = client.patch(
        f"{API}/agency/settings", json={"recruitment_enabled": value}, headers=owner.headers
    )
    assert response.status_code == 200, response.text


def test_every_route_needs_a_session(client):
    for path in ("/dashboard", "/me", "/export.csv"):
        assert client.get(f"{API}/analytics{path}", params={"table": "funnel"}).status_code == 401


def test_recruitment_off_closes_every_route(client, owner):
    set_recruitment(client, owner, False)

    for response in calls(client, owner):
        assert response.status_code == 403
        assert response.json()["detail"] == "Recruitment is turned off for this agency."


def test_the_bench_sales_role_is_refused_everywhere(client, owner):
    bench = invite_and_accept(client, owner, role="bench_sales", name="Bea Bench")

    for response in calls(client, bench):
        assert response.status_code == 403
        assert response.json()["detail"] == "Your role can't use the recruiting features."


def test_a_recruiter_sees_their_own_view_but_not_the_agencys(client, owner, riley, sam):
    assert get(client, riley, "/dashboard").status_code == 403
    assert get(client, riley, "/export.csv", table="funnel").status_code == 403
    assert get(client, riley, "/me").status_code == 200
    # Nobody else's numbers, by id or through the export.
    assert get(client, riley, "/me", recruiter_id=sam.user_id).status_code == 403
    mine = get(client, riley, "/me", recruiter_id=riley.user_id)
    assert mine.status_code == 200 and mine.json()["recruiter"]["name"] == "Riley Recruiter"
    other = get(client, riley, "/export.csv", view="me", table="my_jobs", recruiter_id=sam.user_id)
    assert other.status_code == 403


def test_an_owner_can_open_any_recruiters_view_and_gets_their_own_by_default(client, owner, riley):
    own = get(client, owner, "/me").json()
    assert own["recruiter"] == {"id": owner.user_id, "name": "Olivia Owner"}

    theirs = get(client, owner, "/me", recruiter_id=riley.user_id).json()
    assert theirs["recruiter"]["id"] == riley.user_id
    assert get(client, owner, "/me", recruiter_id=str(uuid.uuid4())).status_code == 404


def test_the_recruiter_view_lists_my_jobs_and_my_queue(client, owner, riley, data):
    view = get(client, riley, "/me").json()

    # Riley's open jobs, oldest first: J1, J3, J5 (R1 is a requirement, and J2 J4 J6 J7 J9 are
    # Sam's or closed). Stage counts are all time, per job: J1 matched c1-c4 + c12 (the early
    # match counts here), contacted c1 c2 c3 c4 + c12, replied c1 c3 c4, screened c1, submitted
    # S1 S2 S8 + S10, interview S1 S2, start S1.
    jobs = {job["title"]: job for job in view["jobs"]}
    assert list(jobs) == ["Job J1", "Job J3", "Job J5"]
    assert jobs["Job J1"]["stages"] == {
        "matched": 5, "contacted": 5, "replied": 3, "screened": 1,
        "submitted": 4, "interview": 2, "start": 1,
    }  # fmt: skip
    assert (jobs["Job J1"]["client"], jobs["Job J1"]["matches_to_review"]) == ("Acme", 2)
    assert (jobs["Job J3"]["matches_to_review"], jobs["Job J5"]["pending_submittals"]) == (2, 1)
    assert jobs["Job J5"]["stages"]["submitted"] == 0

    queue = view["queue"]
    # One submittal waiting (S7 on J5), one conversation (c10's text) and ranked, undecided
    # matches on three jobs: J1 c2 c3, J3 c1 c8 (c7 has no rank), J5 c10 c11.
    assert [(i["candidate"], i["job_title"]) for i in queue["submittals"]["items"]] == [
        ("c10", "Job J5")
    ]
    assert queue["submittals"]["total"] == 1
    assert [
        (i["candidate"], i["channel"], i["job_title"], i["label"])
        for i in queue["replies"]["items"]
    ] == [("c10", "sms", "Job J5", "interested")]
    assert queue["replies"]["total"] == 1  # c5's thread belongs to Sam
    assert queue["matches"]["total"] == 6
    to_review = queue["matches"]["items"]
    assert [(i["job_title"], i["to_review"], i["best_score"]) for i in to_review] == [
        ("Job J1", 2, 80), ("Job J3", 2, 90), ("Job J5", 2, 88),
    ]  # fmt: skip

    # My numbers: the funnel of my jobs and the actions I logged, in the range.
    assert [s["count"] for s in view["funnel"]] == [9, 9, 6, 3, 5, 3, 1]
    assert [(r["name"], r["total"]) for r in view["work_done"]] == [("Riley Recruiter", 15)]
    assert view["time_to_submit"]["count"] == 5
    # By text c1J1 c2J1 c4J1 c1J3 c8J3 c10J5 c11J5; by email c1J1 c3J1 c7J3.
    assert [r["contacted"] for r in view["response_by_channel"]] == [7, 3]


def test_the_queue_follows_the_client_and_job_filters_but_not_the_dates(client, riley, data):
    only_beta = get(client, riley, "/me", client_id=data.id["Beta"]).json()
    assert [j["title"] for j in only_beta["jobs"]] == ["Job J3"]
    assert only_beta["queue"]["submittals"]["total"] == 0
    assert only_beta["queue"]["replies"]["total"] == 0  # c10's reply was about J5, an Acme job
    assert only_beta["queue"]["matches"]["total"] == 2

    one_job = get(client, riley, "/me", job_id=data.id["J5"], **{"from": LAST.isoformat()}).json()
    assert [j["title"] for j in one_job["jobs"]] == ["Job J5"]
    assert one_job["queue"]["submittals"]["total"] == 1
    assert one_job["queue"]["replies"]["total"] == 1
    assert one_job["funnel"][0]["count"] == 0  # the range is the last day only: nothing happened


def test_the_filter_options_follow_the_chosen_recruiter_and_client(client, owner, data):
    options = get(client, owner, "/dashboard").json()["options"]

    assert [p["name"] for p in options["recruiters"]] == [
        "Olivia Owner", "Riley Recruiter", "Sam Scout",
    ]  # fmt: skip
    assert [c["name"] for c in options["clients"]] == ["Acme", "Beta"]
    assert len(options["jobs"]) == 9  # the nine client job orders, no requirement

    mine = get(client, owner, "/dashboard", recruiter_id=data.riley, client_id=data.id["Beta"])
    assert [j["title"] for j in mine.json()["options"]["jobs"]] == ["Job J3"]
    # Beta's jobs, newest first, and the chosen job even though it isn't Beta's.
    picked = get(client, owner, "/dashboard", job_id=data.id["J1"], client_id=data.id["Beta"])
    assert [j["title"] for j in picked.json()["options"]["jobs"]] == [
        "Job J6", "Job J4", "Job J3", "Job J1",
    ]  # fmt: skip


def test_a_vendor_requirement_is_never_offered_or_echoed_as_a_job(client, owner, data):
    # R1 is a Bench Sales requirement: asking for it by id gives an empty page, and its title
    # doesn't reach the filter bar.
    body = get(client, owner, "/dashboard", job_id=data.id["R1"]).json()

    assert [s["count"] for s in body["funnel"]] == [0] * 7
    assert "Job R1" not in [job["title"] for job in body["options"]["jobs"]]


def test_an_unknown_table_or_view_is_refused(client, owner):
    assert get(client, owner, "/export.csv", table="everything").status_code == 400
    assert get(client, owner, "/export.csv", table="funnel", view="all").status_code == 422
    assert (
        get(client, owner, "/export.csv", view="me", table="submittals_by_recruiter").status_code
        == 400
    )


def test_csv_cells_that_look_like_formulas_are_neutralised(client, owner, data, admin_engine):
    execute_as_owner(
        admin_engine,
        "UPDATE job_orders SET title = '=HYPERLINK(1)' WHERE id = :id",
        id=data.id["J9"],
    )

    text = get(client, owner, "/export.csv", table="jobs_without_submittal").content.decode(
        "utf-8-sig"
    )

    assert "'=HYPERLINK(1)" in text and ",=HYPERLINK" not in text


def test_another_agency_never_shows_up(client, owner, riley, data):
    rival = signup(client, agency_name="Rival Staffing", name="Rowan Rival")

    body = get(client, rival, "/dashboard").json()

    assert [s["count"] for s in body["funnel"]] == [0] * 7
    assert body["time_to_submit"]["count"] == 0 and body["time_to_submit"]["median_seconds"] is None
    assert [r["name"] for r in body["submittals_by_recruiter"]["rows"]] == ["Rowan Rival"]
    assert body["jobs_without_submittal"]["total"] == 0 and body["work_done"] == []
    assert body["options"]["clients"] == [] and body["options"]["jobs"] == []
    me = get(client, rival, "/me").json()
    assert me["jobs"] == [] and me["queue"]["matches"]["total"] == 0
    # Asking for another agency's user or job by id finds nothing, and leaks nothing.
    assert get(client, rival, "/me", recruiter_id=riley.user_id).status_code == 404
    spied = get(client, rival, "/dashboard", job_id=data.id["J1"], client_id=data.id["Acme"]).json()
    assert [s["count"] for s in spied["funnel"]] == [0] * 7
    assert spied["options"]["jobs"] == [] and spied["options"]["clients"] == []
