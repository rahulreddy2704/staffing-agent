"""Who performed an action: a user, the system (background jobs), or the AI."""

import uuid
from dataclasses import dataclass
from enum import StrEnum


class ActorType(StrEnum):
    USER = "user"
    SYSTEM = "system"
    AI = "ai"


@dataclass(frozen=True, slots=True)
class Actor:
    type: ActorType
    user_id: uuid.UUID | None = None

    @classmethod
    def user(cls, user_id: uuid.UUID) -> "Actor":
        return cls(ActorType.USER, user_id)

    @classmethod
    def system(cls) -> "Actor":
        return cls(ActorType.SYSTEM)

    @classmethod
    def ai(cls) -> "Actor":
        return cls(ActorType.AI)
