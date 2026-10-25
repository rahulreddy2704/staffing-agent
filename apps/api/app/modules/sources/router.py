import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core.tenancy import Tenant, TenantAdmin
from app.modules.sources import service
from app.modules.sources.models import Source
from app.modules.sources.schemas import (
    CatalogOut,
    PullSummaryOut,
    RawPostingItem,
    RawPostingListOut,
    RawPostingOut,
    RunQueuedOut,
    SourceCreateIn,
    SourceListOut,
    SourceOut,
    SourceRunListOut,
    SourceRunOut,
    SourceTestOut,
    SourceUpdateIn,
)

router = APIRouter(tags=["sources"])


def _out(tenant: Tenant, source: Source) -> SourceOut:
    return _many(tenant, [source])[0]


def _many(tenant: Tenant, sources: list[Source]) -> list[SourceOut]:
    ids = [source.id for source in sources]
    counts = service.posting_counts(tenant, ids)
    runs = service.last_runs(tenant, ids)
    return [
        SourceOut(
            id=source.id,
            name=source.name,
            adapter=source.adapter,
            provider=source.provider,
            config=source.config,
            has_secret=source.secret_encrypted is not None,
            schedule_minutes=source.schedule_minutes,
            enabled=source.enabled,
            next_run_at=source.next_run_at,
            last_run_at=source.last_run_at,
            last_success_at=source.last_success_at,
            last_status=source.last_status,
            last_error=source.last_error,
            consecutive_failures=source.consecutive_failures,
            created_at=source.created_at,
            posting_count=counts.get(source.id, 0),
            last_run=SourceRunOut.model_validate(runs[source.id]) if source.id in runs else None,
        )
        for source in sources
    ]


# Declared before /sources/{source_id} so "catalog" and "summary" aren't read as ids.
@router.get("/sources/catalog")
def source_catalog(tenant: Tenant) -> CatalogOut:
    return CatalogOut(adapters=service.catalog())


@router.get("/sources/summary")
def pull_summary(tenant: Tenant) -> PullSummaryOut:
    return service.pull_summary(tenant)


@router.get("/sources")
def list_sources(tenant: Tenant) -> SourceListOut:
    return SourceListOut(items=_many(tenant, service.list_sources(tenant)))


@router.post("/sources", status_code=201)
def create_source(data: SourceCreateIn, tenant: TenantAdmin) -> SourceOut:
    return _out(tenant, service.create_source(tenant, data))


@router.get("/sources/{source_id}")
def get_source(source_id: uuid.UUID, tenant: Tenant) -> SourceOut:
    return _out(tenant, service.get_source(tenant, source_id))


@router.patch("/sources/{source_id}")
def update_source(source_id: uuid.UUID, data: SourceUpdateIn, tenant: TenantAdmin) -> SourceOut:
    return _out(tenant, service.update_source(tenant, source_id, data))


@router.delete("/sources/{source_id}", status_code=204)
def delete_source(source_id: uuid.UUID, tenant: TenantAdmin) -> Response:
    service.delete_source(tenant, source_id)
    return Response(status_code=204)


@router.post("/sources/{source_id}/test")
def test_source(source_id: uuid.UUID, tenant: TenantAdmin) -> SourceTestOut:
    ok, message = service.test_source(tenant, source_id)
    return SourceTestOut(ok=ok, message=message)


@router.post("/sources/{source_id}/run", status_code=202)
def run_source(source_id: uuid.UUID, tenant: Tenant) -> RunQueuedOut:
    service.queue_run(tenant, source_id)
    return RunQueuedOut(queued=True)


@router.get("/sources/{source_id}/runs")
def list_runs(source_id: uuid.UUID, tenant: Tenant) -> SourceRunListOut:
    runs = service.list_runs(tenant, source_id)
    return SourceRunListOut(items=[SourceRunOut.model_validate(run) for run in runs])


@router.get("/raw-postings")
def list_raw_postings(
    tenant: Tenant,
    source_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> RawPostingListOut:
    filters = service.PostingFilters(source_id=source_id, q=q, limit=limit, offset=offset)
    items, total = service.list_postings(tenant, filters)
    return RawPostingListOut(items=[RawPostingItem.model_validate(p) for p in items], total=total)


@router.get("/raw-postings/{posting_id}")
def get_raw_posting(posting_id: uuid.UUID, tenant: Tenant) -> RawPostingOut:
    return RawPostingOut.model_validate(service.get_posting(tenant, posting_id))
