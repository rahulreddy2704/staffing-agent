import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.events.actor import ActorType
from app.events.models import Activity


class ActorOut(BaseModel):
    id: uuid.UUID
    name: str


class ActivityOut(BaseModel):
    id: uuid.UUID
    actor_type: ActorType
    actor: ActorOut | None
    entity_type: str
    entity_id: uuid.UUID
    action: str
    metadata: dict[str, Any]
    occurred_at: datetime

    @classmethod
    def from_row(cls, activity: Activity, actor_name: str | None) -> "ActivityOut":
        actor = None
        if activity.actor_user_id is not None and actor_name is not None:
            actor = ActorOut(id=activity.actor_user_id, name=actor_name)
        return cls(
            id=activity.id,
            actor_type=activity.actor_type,
            actor=actor,
            entity_type=activity.entity_type,
            entity_id=activity.entity_id,
            action=activity.action,
            metadata=activity.meta,
            occurred_at=activity.occurred_at,
        )


class ActivityListOut(BaseModel):
    items: list[ActivityOut]
