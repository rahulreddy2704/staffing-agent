"""The Bench page's list: who's on it, filters, counts and sorting."""

import pytest

from tests.modules.bench.helpers import add_candidate, days_ago, list_bench, put_on_bench
from tests.support import invite_and_accept, signup


@pytest.fixture
def world(client):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    people = {}
    for name, fields in {
        "Asha H1B": {"work_authorization": "h1b", "bench_since": days_ago(40),
                     "tax_terms_ok": ["c2c"], "marketing_owner_user_id": recruiter.user_id},
        "Ben GC": {"work_authorization": "green_card", "bench_since": days_ago(5),
                   "bench_status": "marketing", "tax_terms_ok": ["w2"], "remote_only": True},
        "Cai Opt": {"work_authorization": "opt_ead", "bench_since": days_ago(90),
                    "bench_status": "placed"},
        "Dev Stem": {"work_authorization": "stem_opt_ead", "bench_since": days_ago(15),
                     "bench_status": "interviewing", "tax_terms_ok": ["c2c", "w2"],
                     "marketing_owner_user_id": owner.user_id},
    }.items():  # fmt: skip
        cid = add_candidate(owner, name, skills=["Java"] if name != "Ben GC" else ["Python"])
        put_on_bench(client, owner, cid, **fields)
        people[name] = cid
    add_candidate(owner, "Eve NotBench")
    return owner, recruiter, people


def names(listing) -> list[str]:
    return [item["full_name"] for item in listing["items"]]


def test_only_bench_consultants_longest_first_placed_last(client, world):
    owner, _, _ = world
    listing = list_bench(client, owner)
    assert names(listing) == ["Asha H1B", "Dev Stem", "Ben GC", "Cai Opt"]
    assert [i["days_on_bench"] for i in listing["items"]] == [40, 15, 5, None]
    assert listing["total"] == 4
    assert listing["counts"] == {
        "on_bench": 1, "marketing": 1, "submitted": 0, "interviewing": 1, "placed": 1, "paused": 0,
    }  # fmt: skip
    asha = listing["items"][0]
    assert (asha["work_authorization"], asha["marketing_owner"]["name"]) == (
        "h1b",
        "Riley Recruiter",
    )


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"status": ["on_bench", "marketing"]}, ["Asha H1B", "Ben GC"]),
        ({"visa": ["opt_ead", "stem_opt_ead"]}, ["Dev Stem", "Cai Opt"]),
        ({"owner": "unassigned"}, ["Ben GC", "Cai Opt"]),
        ({"tax_term": "c2c"}, ["Asha H1B", "Dev Stem"]),
        ({"remote_only": "true"}, ["Ben GC"]),
        ({"min_days": 10}, ["Asha H1B", "Dev Stem"]),
        ({"q": "python"}, ["Ben GC"]),
        # Surname first, like the candidate list: GC, H1B, Opt, Stem.
        ({"sort": "name"}, ["Ben GC", "Asha H1B", "Cai Opt", "Dev Stem"]),
    ],
)
def test_filters_and_sorts(client, world, params, expected):
    owner, _, _ = world
    assert names(list_bench(client, owner, **params)) == expected


def test_owner_filters(client, world):
    owner, recruiter, _ = world
    assert names(list_bench(client, owner, owner="me")) == ["Dev Stem"]
    assert names(list_bench(client, owner, owner=recruiter.user_id)) == ["Asha H1B"]
    assert names(list_bench(client, recruiter, owner="me")) == ["Asha H1B"]
    response = client.get("/api/v1/bench", params={"owner": "nobody"}, headers=owner.headers)
    assert response.status_code == 400


def test_counts_ignore_the_status_filter_but_keep_the_others(client, world):
    owner, _, _ = world
    listing = list_bench(client, owner, status="placed", tax_term="c2c")
    assert names(listing) == []
    assert listing["counts"]["on_bench"] == 1 and listing["counts"]["interviewing"] == 1
