"""Retention: per-agency period (pending legal review), the daily sweep, and what it keeps."""

import uuid

import pytest
from sqlalchemy import select

from app.core.errors import DomainError
from app.core.tenancy import tenant_session
from app.events.models import Activity
from app.modules.candidates.erasure import ANONYMISED_NAME
from app.modules.candidates.models import Candidate
from app.modules.retention import policy
from app.modules.retention.sweep import sweep_agency
from tests.modules.matching.helpers import add_candidate
from tests.support import API, execute_as_owner, invite_and_accept, signup


@pytest.fixture
def owner(client):
    return signup(client)


def backdate(admin_engine, candidate_id, *, months: int, contacted_months: int | None = None):
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET updated_at = now() - make_interval(months => :m) WHERE id = :id",
        m=months,
        id=candidate_id,
    )
    if contacted_months is not None:
        execute_as_owner(
            admin_engine,
            "UPDATE candidates SET last_contacted_at = now() - make_interval(months => :m)"
            " WHERE id = :id",
            m=contacted_months,
            id=candidate_id,
        )


def name_of(agency_id, candidate_id) -> str:
    with tenant_session(agency_id) as db:
        return db.get(Candidate, candidate_id).full_name


def test_the_default_is_24_months_and_a_bad_stored_value_falls_back():
    assert policy.policy_for(None).anonymise_after_months == 24
    twelve = policy.policy_for({"retention": {"anonymise_after_months": 12}})
    assert twelve.anonymise_after_months == 12
    too_small = policy.policy_for({"retention": {"anonymise_after_months": 5}})
    assert too_small.anonymise_after_months == 24


@pytest.mark.parametrize("months", [11, 121])
def test_limits_outside_the_minimum_and_maximum_are_refused(months):
    with pytest.raises(DomainError):
        policy.validate(months)


def test_owners_read_and_set_the_period_and_others_cannot(client, owner):
    current = client.get(f"{API}/agency/retention", headers=owner.headers).json()
    assert current["anonymise_after_months"] == 24

    saved = client.put(
        f"{API}/agency/retention", json={"anonymise_after_months": 12}, headers=owner.headers
    )
    refused = client.put(
        f"{API}/agency/retention", json={"anonymise_after_months": 6}, headers=owner.headers
    )
    as_text = client.put(
        f"{API}/agency/retention", json={"anonymise_after_months": "12"}, headers=owner.headers
    )

    assert saved.status_code == 200 and saved.json()["anonymise_after_months"] == 12
    assert saved.json()["status"] == "pending legal review"
    assert refused.status_code == 400
    assert as_text.status_code == 422


def test_a_recruiter_cannot_change_the_period(client, owner):
    recruiter = invite_and_accept(client, owner, role="recruiter")

    response = client.put(
        f"{API}/agency/retention", json={"anonymise_after_months": 12}, headers=recruiter.headers
    )

    assert response.status_code == 403


def test_a_candidate_inactive_past_the_limit_is_anonymised_and_a_recent_one_is_not(
    client, owner, admin_engine
):
    old = add_candidate(owner, "Old Person")
    recent = add_candidate(owner, "Recent Person")
    backdate(admin_engine, old, months=25)
    agency_id = uuid.UUID(owner.agency_id)

    assert sweep_agency(agency_id) == 1

    assert name_of(agency_id, old) == ANONYMISED_NAME
    assert name_of(agency_id, recent) == "Recent Person"


def test_the_agencys_own_period_decides(client, owner, admin_engine):
    candidate = add_candidate(owner, "Thirteen Months")
    backdate(admin_engine, candidate, months=13)
    agency_id = uuid.UUID(owner.agency_id)

    assert sweep_agency(agency_id) == 0  # default 24 months: kept

    client.put(
        f"{API}/agency/retention", json={"anonymise_after_months": 12}, headers=owner.headers
    )

    assert sweep_agency(agency_id) == 1
    assert name_of(agency_id, candidate) == ANONYMISED_NAME


def test_a_recent_contact_counts_as_activity(client, owner, admin_engine):
    candidate = add_candidate(owner, "Contacted Lately")
    backdate(admin_engine, candidate, months=30, contacted_months=1)

    assert sweep_agency(uuid.UUID(owner.agency_id)) == 0


def test_the_audit_trail_stays_but_loses_its_metadata(client, owner, admin_engine):
    candidate = add_candidate(owner, "Audited Person")
    backdate(admin_engine, candidate, months=25)
    agency_id = uuid.UUID(owner.agency_id)

    sweep_agency(agency_id)

    with tenant_session(agency_id) as db:
        rows = list(db.scalars(select(Activity).where(Activity.entity_id == candidate)))
        anonymised = [r for r in rows if r.action == "candidate.anonymised"]
        others = [r for r in rows if r.action != "candidate.anonymised"]
        assert anonymised and anonymised[0].actor_type == "system"
        assert others and all(r.meta == {} for r in others)
