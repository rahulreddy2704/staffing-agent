import uuid
from collections.abc import Sequence

from sqlalchemy import and_, or_, select, tuple_
from sqlalchemy.orm import Session

from app.events.models import Activity
from app.modules.auth.models import User

# Entity types whose activity only owners and admins may read (e.g. invitees' emails).
ADMIN_ONLY_ENTITY_TYPES = frozenset({"invite"})


def list_activities(
    db: Session,
    *,
    is_admin: bool,
    limit: int = 20,
    before_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    entities: Sequence[tuple[str, uuid.UUID]] | None = None,
) -> list[tuple[Activity, str | None]]:
    """Newest first, with the acting user's name.

    `entities` limits the list to any of several (entity_type, entity_id) pairs, e.g. a
    candidate and its resumes.

    Pages backwards with `before_id` (the last id of the previous page). The cursor compares
    (occurred_at, id) because rows written in one transaction share a timestamp.
    """
    stmt = (
        select(Activity, User.name)
        .outerjoin(User, User.id == Activity.actor_user_id)
        .order_by(Activity.occurred_at.desc(), Activity.id.desc())
        .limit(limit)
    )
    if not is_admin:
        stmt = stmt.where(Activity.entity_type.not_in(ADMIN_ONLY_ENTITY_TYPES))
    if before_id is not None:
        cursor = db.get(Activity, before_id)
        if cursor is None:
            return []
        stmt = stmt.where(
            tuple_(Activity.occurred_at, Activity.id) < tuple_(cursor.occurred_at, cursor.id)
        )
    if entity_type is not None:
        stmt = stmt.where(Activity.entity_type == entity_type)
    if entity_id is not None:
        stmt = stmt.where(Activity.entity_id == entity_id)
    if entities is not None:
        if not entities:
            return []
        stmt = stmt.where(
            or_(*(and_(Activity.entity_type == t, Activity.entity_id == i) for t, i in entities))
        )
    return [(row[0], row[1]) for row in db.execute(stmt)]
