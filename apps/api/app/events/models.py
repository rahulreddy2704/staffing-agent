import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Enum, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.events.actor import ActorType

if TYPE_CHECKING:
    from app.modules.auth.models import User


class Activity(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """Append-only event log. Every create/update/send writes a row; analytics read from here.

    The app's database role has no UPDATE or DELETE privilege on this table, and a user who
    appears in it can't be deleted (the actor foreign key has no ON DELETE action).
    """

    __tablename__ = "activities"
    __table_args__ = (
        Index("ix_activities_agency_occurred", "agency_id", "occurred_at"),
        Index("ix_activities_agency_entity", "agency_id", "entity_type", "entity_id"),
        Index("ix_activities_agency_action", "agency_id", "action", "occurred_at"),
        same_agency_fk("activities", "actor_user_id", "users"),
    )

    # Same column as TenantScoped's, minus the single-column index: the composite indexes
    # above all start with agency_id.
    agency_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agencies.id", ondelete="CASCADE"))
    actor_type: Mapped[ActorType] = mapped_column(
        Enum(
            ActorType,
            name="actor_type",
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda members: [m.value for m in members],
        )
    )
    actor_user_id: Mapped[uuid.UUID | None]
    entity_type: Mapped[str] = mapped_column(String(64))
    entity_id: Mapped[uuid.UUID]
    action: Mapped[str] = mapped_column(String(100))
    # `metadata` is reserved on SQLAlchemy models, so the attribute is `meta`.
    meta: Mapped[dict[str, Any]] = mapped_column(
        "metadata", default=dict, server_default=text("'{}'::jsonb")
    )
    occurred_at: Mapped[datetime] = mapped_column(server_default=func.now())

    # Tells the unit of work to insert a new user before activities that reference it.
    # lazy="raise": read actor names with an explicit join (see events/service.py).
    actor_user: Mapped["User | None"] = relationship(
        primaryjoin="Activity.actor_user_id == User.id",
        foreign_keys="Activity.actor_user_id",
        lazy="raise",
    )
