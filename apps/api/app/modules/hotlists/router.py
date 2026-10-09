import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant
from app.modules.auth.access import in_hotlist_item_scope
from app.modules.hotlists import service
from app.modules.hotlists.models import ItemStatus
from app.modules.hotlists.schemas import (
    HotlistBatchOut,
    HotlistConsultantOut,
    HotlistCounts,
    HotlistItemOut,
    HotlistItemUpdateIn,
    HotlistOut,
    HotlistOverviewOut,
    HotlistRunOut,
    HotlistSummaryOut,
)

router = APIRouter(tags=["hotlists"])


@router.get("/hotlists")
def list_hotlists(
    tenant: Tenant,
    owner: Annotated[str | None, Query(max_length=40)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> HotlistOverviewOut:
    result = service.list_hotlists(tenant, owner=owner, q=q, limit=limit, offset=offset)
    return HotlistOverviewOut(
        items=[
            HotlistSummaryOut(
                consultant=HotlistConsultantOut.model_validate(summary.candidate),
                run=HotlistRunOut.model_validate(summary.run) if summary.run else None,
                counts=HotlistCounts(**summary.counts),
                top=[HotlistItemOut.build(item) for item in summary.top],
            )
            for summary in result.items
        ],
        total=result.total,
        refreshing=result.refreshing,
    )


@router.post("/hotlists/refresh", status_code=202)
def refresh_hotlists(tenant: Tenant) -> HotlistBatchOut:
    batch = service.request_refresh(tenant)
    return HotlistBatchOut(batch_id=batch.id, queued=len(batch.runs))


@router.get("/candidates/{candidate_id}/hotlist")
def consultant_hotlist(
    candidate_id: uuid.UUID,
    tenant: Tenant,
    status: Annotated[list[ItemStatus], Query(max_length=3)] = [],  # noqa: B006
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> HotlistOut:
    result = service.consultant_hotlist(
        tenant, candidate_id, statuses=status, limit=limit, offset=offset
    )
    return HotlistOut(
        consultant=HotlistConsultantOut.model_validate(result.candidate),
        run=HotlistRunOut.model_validate(result.run) if result.run else None,
        stale=result.stale,
        counts=HotlistCounts(**result.counts),
        items=[HotlistItemOut.build(item) for item in result.items],
        total=result.total,
    )


@router.post("/candidates/{candidate_id}/hotlist/refresh", status_code=202)
def refresh_consultant_hotlist(candidate_id: uuid.UUID, tenant: Tenant) -> HotlistRunOut:
    return HotlistRunOut.model_validate(service.request_consultant_refresh(tenant, candidate_id))


@router.patch("/hotlist-items/{item_id}", dependencies=[in_hotlist_item_scope])
def update_item(item_id: uuid.UUID, data: HotlistItemUpdateIn, tenant: Tenant) -> HotlistItemOut:
    return HotlistItemOut.build(service.update_item(tenant, item_id, data))
