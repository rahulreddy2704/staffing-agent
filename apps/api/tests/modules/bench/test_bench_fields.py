"""Bench fields on a candidate: joining and leaving the bench, status changes, validation."""

import pytest

from tests.modules.bench.helpers import add_candidate, days_ago, patch, put_on_bench, today
from tests.support import API, activity_rows, invite_and_accept, signup


@pytest.fixture
def owner(client):
    return signup(client)


def bench_actions(admin_engine, agency_id: str) -> list[tuple[str, dict]]:
    rows = activity_rows(admin_engine, agency_id)
    return [(r["action"], r["metadata"]) for r in rows if r["action"].startswith("candidate.bench")]


def test_joining_the_bench_defaults_the_status_and_date(client, owner, admin_engine):
    cid = add_candidate(owner, "Ravi Kumar", work_authorization="h1b")
    body = put_on_bench(client, owner, cid)
    assert (body["is_bench"], body["bench_status"], body["bench_since"]) == (
        True, "on_bench", today().isoformat(),
    )  # fmt: skip
    assert body["days_on_bench"] == 0
    assert bench_actions(admin_engine, owner.agency_id) == [
        ("candidate.bench_added", {"status": "on_bench"})
    ]


def test_days_on_bench_count_from_the_bench_date(client, owner):
    cid = add_candidate(owner, "Mei Chen")
    body = put_on_bench(client, owner, cid, bench_status="marketing", bench_since=days_ago(12))
    assert (body["bench_status"], body["days_on_bench"]) == ("marketing", 12)
    # Editing the date later is a plain field change.
    body = patch(client, owner, cid, bench_since=days_ago(30)).json()
    assert body["days_on_bench"] == 30


def test_placed_on_the_bench_means_placed(client, owner, admin_engine):
    cid = add_candidate(owner, "Arjun Rao")
    put_on_bench(client, owner, cid, bench_since=days_ago(20))
    placed = patch(client, owner, cid, bench_status="placed").json()
    assert (placed["status"], placed["days_on_bench"]) == ("placed", None)
    back = patch(client, owner, cid, bench_status="marketing").json()
    assert (back["status"], back["days_on_bench"]) == ("active", 20)
    assert [a for a, _ in bench_actions(admin_engine, owner.agency_id)].count(
        "candidate.bench_status_changed"
    ) == 2


def test_do_not_use_is_never_overwritten(client, owner):
    cid = add_candidate(owner, "Dana Lee", status="do_not_use")
    put_on_bench(client, owner, cid)
    assert patch(client, owner, cid, bench_status="placed").json()["status"] == "do_not_use"


def test_leaving_the_bench_keeps_the_consultant_details(client, owner, admin_engine):
    cid = add_candidate(owner, "Sara Ali")
    put_on_bench(
        client, owner, cid, work_authorization="stem_opt_ead", visa_expiry="2027-05-31",
        target_rate_min=55, target_rate_max=65, tax_terms_ok=["w2", "c2c", "c2c"],
        relocation_ok=True, preferred_locations=["Dallas, TX", "Austin, TX", "Dallas, TX"],
        remote_only=False,
    )  # fmt: skip
    body = patch(client, owner, cid, is_bench=False).json()
    assert (body["is_bench"], body["bench_status"], body["bench_since"]) == (False, None, None)
    assert body["work_authorization"] == "stem_opt_ead"
    assert (body["target_rate_min"], body["target_rate_max"], body["target_rate_unit"]) == (
        "55.00", "65.00", "hour",
    )  # fmt: skip
    assert body["tax_terms_ok"] == ["c2c", "w2"]
    assert body["preferred_locations"] == ["Dallas, TX", "Austin, TX"]
    assert "candidate.bench_removed" in [a for a, _ in bench_actions(admin_engine, owner.agency_id)]


def test_a_marketing_owner_must_be_an_active_teammate(client, owner):
    recruiter = invite_and_accept(client, owner)
    cid = add_candidate(owner, "Omar Haddad")
    body = put_on_bench(client, owner, cid, marketing_owner_user_id=recruiter.user_id)
    assert body["marketing_owner"]["name"] == "Riley Recruiter"
    other = signup(client, agency_name="Other Agency")
    response = patch(client, owner, cid, marketing_owner_user_id=other.user_id)
    assert response.status_code == 400
    assert response.json()["detail"] == "The marketing owner must be an active team member."


RATE_ORDER = "The minimum target rate is above the maximum."
FUTURE = "The bench start date can't be in the future."
NO_STATUS = "Choose a bench status, or remove the consultant from the bench."


@pytest.mark.parametrize(
    ("body", "status", "detail"),
    [
        ({"target_rate_min": 90, "target_rate_max": 60}, 400, RATE_ORDER),
        ({"bench_since": "2999-01-01"}, 400, FUTURE),
        ({"bench_status": None}, 400, NO_STATUS),
        ({"tax_terms_ok": ["corp"]}, 422, None),
        ({"preferred_locations": [f"City {i}" for i in range(11)]}, 422, None),
        ({"is_bench": None}, 422, None),
    ],
)  # fmt: skip
def test_invalid_bench_fields_are_refused(client, owner, body, status, detail):
    cid = add_candidate(owner, "Val Idate")
    put_on_bench(client, owner, cid)
    response = patch(client, owner, cid, **body)
    assert response.status_code == status, response.text
    if detail:
        assert response.json()["detail"] == detail


def test_a_bench_date_needs_the_bench(client, owner):
    cid = add_candidate(owner, "Not Bench")
    response = patch(client, owner, cid, bench_since=days_ago(3))
    assert response.status_code == 400
    assert response.json()["detail"] == "Only a consultant on the bench has a bench start date."


def test_a_yearly_target_keeps_its_unit_and_edits_are_locked(client, owner):
    cid = add_candidate(owner, "Year Rate")
    body = put_on_bench(client, owner, cid, target_rate_min=120_000, target_rate_unit="year",
                        relocation_ok=False)  # fmt: skip
    assert body["target_rate_unit"] == "year"
    assert {"relocation_ok", "target_rate_min", "target_rate_unit"} <= set(body["edited_fields"])


def test_the_candidate_list_can_include_or_exclude_the_bench(client, owner):
    on = add_candidate(owner, "On Bench")
    off = add_candidate(owner, "Off Bench")
    put_on_bench(client, owner, on)
    ids = lambda **params: {  # noqa: E731
        c["id"]
        for c in client.get(f"{API}/candidates", params=params, headers=owner.headers).json()[
            "items"
        ]
    }
    assert ids(bench="true") == {on}
    assert ids(bench="false") == {off}
    assert ids() == {on, off}
