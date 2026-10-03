"""The bench hard filters through the API, in both directions: a consultant's hotlist and a
requirement's matches. Visa and tax terms block (rule 17); so does an earlier submission to the
same end client or role (rule 18)."""

from tests.modules.hotlists.helpers import hotlist, listed, open_requirement, refresh, sent
from tests.modules.matching.helpers import matches, ranked_ids, rerun
from tests.modules.submissions.helpers import bench_consultant, requirement
from tests.support import signup


def test_a_consultant_never_sees_a_role_their_visa_or_tax_terms_block(client, admin_engine):
    owner = signup(client)
    fits = open_requirement(client, owner, admin_engine, tax_terms=["c2c"])
    blocked = [
        open_requirement(client, owner, admin_engine, work_auth_blocked=["h1b"]),
        open_requirement(
            client, owner, admin_engine, work_auth_allowed=["us_citizen", "green_card"]
        ),
        open_requirement(client, owner, admin_engine, tax_terms=["w2"]),
        open_requirement(client, owner, admin_engine, c2c_allowed=False),
    ]
    consultant = bench_consultant(owner)  # H-1B, takes C2C only

    body = refresh(client, owner, consultant)

    assert listed(body) == [fits]
    assert body["run"]["excluded"]["visa"] == 2
    assert body["run"]["excluded"]["tax_terms"] == 2
    # The other direction: the requirements' bench matching never ranks them either.
    for job_id in blocked:
        rerun(client, owner, job_id)
        assert ranked_ids(matches(client, owner, job_id)) == []
    assert matches(client, owner, blocked[0])["run"]["excluded"]["visa"] == 1
    assert matches(client, owner, blocked[2])["run"]["excluded"]["tax_terms"] == 1
    rerun(client, owner, fits)
    assert ranked_ids(matches(client, owner, fits)) == [consultant]


def test_a_consultant_already_sent_to_an_end_client_is_not_offered_it_again(client, admin_engine):
    owner = signup(client)
    applied_to = open_requirement(client, owner, admin_engine, end_client="Harrowgate Financial")
    # Another vendor's posting for the same client ("N.A." is a legal form, not a new name).
    same_client = open_requirement(
        client, owner, admin_engine, title="Java Lead", end_client="Harrowgate Financial, N.A."
    )
    other = open_requirement(
        client, owner, admin_engine, title="Java Engineer", end_client="Northwind Bank"
    )
    consultant = bench_consultant(owner)
    sent(owner, consultant, applied_to, "Harrowgate Financial")

    body = refresh(client, owner, consultant)

    assert listed(body) == [other]
    assert body["run"]["excluded"]["submitted"] == 2
    rerun(client, owner, same_client)
    assert ranked_ids(matches(client, owner, same_client)) == []
    assert matches(client, owner, same_client)["run"]["excluded"]["submitted"] == 1
    # The requirement they were applied to keeps them, so the match can show as applied.
    rerun(client, owner, applied_to)
    assert ranked_ids(matches(client, owner, applied_to)) == [consultant]


def test_the_same_role_through_another_vendor_is_blocked_too(client, admin_engine):
    owner = signup(client)
    group = "4d1f5a3c-0000-4000-8000-000000000001"
    applied_to = open_requirement(client, owner, admin_engine, dedupe_group_id=group)
    # No end client named, but BS2 grouped it with the posting already applied to.
    repost = open_requirement(client, owner, admin_engine, title="Java Lead", dedupe_group_id=group)
    consultant = bench_consultant(owner)
    sent(owner, consultant, applied_to, "Confidential")

    body = refresh(client, owner, consultant)

    assert repost not in listed(body)
    assert body["run"]["excluded"]["submitted"] == 2


def test_a_new_requirement_ranks_the_bench_and_refreshes_hotlists_on_its_own(client):
    owner = signup(client)
    consultant = bench_consultant(owner)

    # Reading the posting (here the AI is off, so the parse fails) queues the bench matching.
    job = requirement(client, owner, location="Remote")

    listing = matches(client, owner, job["id"])
    assert listing["run"]["status"] == "completed"
    assert ranked_ids(listing) == [consultant]
    body = hotlist(client, owner, consultant)
    assert body["run"]["trigger"] == "new_job"
    assert listed(body) == [job["id"]]
