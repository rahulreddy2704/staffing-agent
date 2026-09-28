"""The hard filters, through a real run: who is excluded, why, and what's flagged."""

import pytest

from tests.modules.matching.helpers import active_job, add_candidate, matches
from tests.support import signup

JAVA = ["Java", "Spring Boot", "PostgreSQL"]


@pytest.fixture
def owner(client):
    return signup(client)


def names(listing) -> set[str]:
    return {item["candidate"]["full_name"] for item in listing["items"]}


def test_each_filter_excludes_and_is_counted(client, owner):
    add_candidate(owner, "Ada Keep", skills=JAVA)
    add_candidate(owner, "Ben Placed", skills=JAVA, status="placed")
    add_candidate(owner, "Cy Unreachable", skills=JAVA, email_opt_out=True, sms_opt_in=False)
    add_candidate(owner, "Dee Texts", skills=JAVA, email_opt_out=True, sms_opt_in=True)
    add_candidate(owner, "Eve Visa", skills=JAVA, work_authorization="h1b")
    add_candidate(owner, "Fay Citizen", skills=JAVA, work_authorization="us_citizen")
    add_candidate(owner, "Gus Denver", skills=JAVA, city="Denver", state="CO")
    add_candidate(owner, "Hal Pricey", skills=JAVA, rate=90, rate_unit="hour")
    job = active_job(client, owner, work_auth_allowed=["us_citizen", "green_card"])

    listing = matches(client, owner, job["id"])
    assert names(listing) == {"Ada Keep", "Dee Texts", "Fay Citizen"}
    run = listing["run"]
    assert run["status"] == "completed"
    assert run["candidates_total"] == 8
    assert run["eligible_count"] == 3
    assert run["excluded"] == {
        "status": 1, "opted_out": 1, "work_authorization": 1, "location": 1, "rate": 1,
    }  # fmt: skip


def test_unknown_values_pass_with_a_flag(client, owner):
    add_candidate(owner, "Ida Unknown", skills=JAVA, city=None, state=None)
    add_candidate(owner, "Jo NoAuth", skills=JAVA, work_authorization=None)
    job = active_job(client, owner, work_auth_allowed=["us_citizen"])
    flags = {
        i["candidate"]["full_name"]: i["flags"] for i in matches(client, owner, job["id"])["items"]
    }
    assert flags == {
        "Ida Unknown": ["work_authorization_unknown", "location_unknown"],
        "Jo NoAuth": ["work_authorization_unknown"],
    }


def test_rates_are_compared_in_the_jobs_unit_with_leeway(client, owner):
    add_candidate(owner, "Kim Within", skills=JAVA, rate=75, rate_unit="hour")  # 70 + 10%
    add_candidate(owner, "Lou Over", skills=JAVA, rate=78, rate_unit="hour")
    add_candidate(owner, "Mo Salary", skills=JAVA, rate=140_000, rate_unit="year")  # $67/hr
    add_candidate(owner, "Ned Salary", skills=JAVA, rate=180_000, rate_unit="year")  # $87/hr
    job = active_job(client, owner, pay_rate_max=70, rate_unit="hour")
    listing = matches(client, owner, job["id"])
    assert names(listing) == {"Kim Within", "Mo Salary"}
    flags = {i["candidate"]["full_name"]: i["flags"] for i in listing["items"]}
    assert flags["Kim Within"] == ["rate_above_max"]
    assert flags["Mo Salary"] == []


def test_the_bill_rate_is_a_hard_ceiling_without_a_pay_rate(client, owner):
    add_candidate(owner, "Oli Under", skills=JAVA, rate=95, rate_unit="hour")
    add_candidate(owner, "Pat Over", skills=JAVA, rate=101, rate_unit="hour")
    job = active_job(client, owner, pay_rate_max=None, bill_rate=100, rate_unit="hour")
    assert names(matches(client, owner, job["id"])) == {"Oli Under"}


def test_remote_jobs_ignore_location(client, owner):
    add_candidate(owner, "Quinn Seattle", skills=JAVA, city="Seattle", state="WA")
    add_candidate(owner, "Remy Dallas", skills=JAVA)
    job = active_job(client, owner, remote_type="remote", city=None, state=None)
    assert names(matches(client, owner, job["id"])) == {"Quinn Seattle", "Remy Dallas"}


def test_candidates_without_any_matching_words_are_not_retrieved(client, owner):
    add_candidate(owner, "Sam Nurse", title="Registered Nurse", skills=["BLS", "ACLS"])
    add_candidate(owner, "Tia Java", skills=["Java"])
    job = active_job(client, owner)
    listing = matches(client, owner, job["id"])
    assert names(listing) == {"Tia Java"}
    assert listing["run"]["eligible_count"] == 2
    assert listing["run"]["retrieved_count"] == 1
