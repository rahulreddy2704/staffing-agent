"""log_activity(): the one way to record that something happened.

Call it in the same transaction as the change it describes, so both commit or neither does.
"""

import json
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.events.actor import Actor, ActorType
from app.events.models import Activity

_ACTION = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


def log_activity(
    db: Session,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
    agency_id: uuid.UUID | None = None,
    occurred_at: datetime | None = None,
) -> Activity:
    """Add an activity row to `db` (committed with the caller's transaction).

    `action` is "<entity>.<verb>" in the past tense, e.g. "invite.created". In a tenant
    session `agency_id` is filled in automatically; a system session must pass it.
    """
    if not _ACTION.match(action):
        raise ValueError(f"Invalid activity action {action!r}; use '<entity>.<verb>'")
    if actor.type is ActorType.USER and actor.user_id is None:
        raise ValueError("A user actor needs a user_id")

    activity = Activity(
        actor_type=actor.type,
        actor_user_id=actor.user_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        # Round-trip through JSON so UUIDs, datetimes and enums are stored as plain strings.
        meta=json.loads(json.dumps(metadata or {}, default=str)),
    )
    if agency_id is not None:
        activity.agency_id = agency_id
    if occurred_at is not None:
        activity.occurred_at = occurred_at
    db.add(activity)
    return activity
