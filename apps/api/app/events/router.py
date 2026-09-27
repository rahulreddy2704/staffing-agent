import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant
from app.events import service
from app.events.schemas import ActivityListOut, ActivityOut

router = APIRouter(prefix="/activities", tags=["activities"])


@router.get("", response_model=ActivityListOut)
def list_activities(
    tenant: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    before_id: uuid.UUID | None = None,
    entity_type: Annotated[str | None, Query(max_length=64)] = None,
    entity_id: uuid.UUID | None = None,
) -> ActivityListOut:
    rows = service.list_activities(
        tenant.db,
        is_admin=tenant.is_admin,
        limit=limit,
        before_id=before_id,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    return ActivityListOut(items=[ActivityOut.from_row(activity, name) for activity, name in rows])
