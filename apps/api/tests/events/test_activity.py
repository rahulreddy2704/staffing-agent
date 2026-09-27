import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.core.security import Role
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor, ActorType
from app.modules.auth.models import User
from tests.support import (
    API,
    ActivityGuard,
    activity_rows,
    create_invite,
    invite_and_accept,
    signup,
)


@pytest.mark.parametrize("action", ["created", "Invite.Created", "invite created", "invite."])
def test_actions_must_be_entity_dot_verb(action):
    with pytest.raises(ValueError, match="Invalid activity action"):
        log_activity(
            Session(), actor=Actor.system(), action=action, entity_type="x", entity_id=uuid.uuid4()
        )


def test_a_user_actor_needs_a_user_id():
    with pytest.raises(ValueError, match="user_id"):
        log_activity(
            Session(),
            actor=Actor(ActorType.USER),
            action="invite.created",
            entity_type="invite",
            entity_id=uuid.uuid4(),
        )


def test_metadata_is_stored_as_plain_json(client, admin_engine):
    owner = signup(client)
    entity_id = uuid.uuid4()
    when = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        log_activity(
            db,
            actor=Actor.ai(),
            action="resume.parsed",
            entity_type="resume",
            entity_id=entity_id,
            metadata={"id": entity_id, "at": when, "role": Role.ADMIN, "fields": ["a", "b"]},
        )
        db.commit()
    row = next(
        r for r in activity_rows(admin_engine, owner.agency_id) if r["action"] == "resume.parsed"
    )
    assert row["actor_type"] == "ai"
    assert row["actor_user_id"] is None
    assert row["metadata"] == {
        "id": str(entity_id),
        "at": str(when),
        "role": "admin",
        "fields": ["a", "b"],
    }


def test_activities_endpoint_lists_newest_first_with_actor_names(client):
    owner = signup(client)
    create_invite(client, owner)
    items = client.get(f"{API}/activities", headers=owner.headers).json()["items"]
    assert [item["action"] for item in items[:2]] == ["invite.sent", "invite.created"]
    assert items[0]["actor_type"] == "system"
    assert items[0]["actor"] is None
    assert items[1]["actor"] == {"id": owner.user_id, "name": "Olivia Owner"}
    assert {item["action"] for item in items[2:]} == {"agency.created", "user.created"}


def test_activities_endpoint_filters_and_pages(client):
    owner = signup(client)
    invite = create_invite(client, owner)
    by_entity = client.get(
        f"{API}/activities", params={"entity_id": invite["id"]}, headers=owner.headers
    ).json()["items"]
    assert sorted(item["action"] for item in by_entity) == ["invite.created", "invite.sent"]

    by_type = client.get(
        f"{API}/activities", params={"entity_type": "agency"}, headers=owner.headers
    ).json()["items"]
    assert [item["action"] for item in by_type] == ["agency.created"]

    too_many = client.get(f"{API}/activities", params={"limit": 500}, headers=owner.headers)
    assert too_many.status_code == 422


def test_paging_one_at_a_time_reaches_every_activity(client):
    """Signup writes two activities with the same timestamp; the cursor must not skip one."""
    owner = signup(client)
    create_invite(client, owner)
    everything = client.get(f"{API}/activities", headers=owner.headers).json()["items"]
    seen, cursor = [], None
    while True:
        params = {"limit": 1} | ({"before_id": cursor} if cursor else {})
        page = client.get(f"{API}/activities", params=params, headers=owner.headers).json()
        if not page["items"]:
            break
        seen.append(page["items"][0]["id"])
        cursor = page["items"][0]["id"]
    assert seen == [item["id"] for item in everything]
    assert len(seen) == 4


def test_recruiters_do_not_see_invite_activity(client):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    create_invite(client, owner)
    as_owner = client.get(f"{API}/activities", headers=owner.headers).json()["items"]
    as_recruiter = client.get(f"{API}/activities", headers=recruiter.headers).json()["items"]
    assert any(item["entity_type"] == "invite" for item in as_owner)
    assert as_recruiter
    assert all(item["entity_type"] != "invite" for item in as_recruiter)


@pytest.mark.allow_silent_writes
def test_the_activity_guard_catches_a_write_without_an_activity(client):
    owner = signup(client)
    guard = ActivityGuard()
    guard.install()
    try:
        with tenant_session(uuid.UUID(owner.agency_id)) as db:
            user = db.get(User, uuid.UUID(owner.user_id))
            user.name = "Changed Silently"
            db.commit()
    finally:
        guard.uninstall()
    assert guard.violations == ["update User"]
