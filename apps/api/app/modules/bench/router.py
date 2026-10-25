from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.core.csv_export import csv_response
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.bench import dashboard, my_day, service
from app.modules.bench.schemas import (
    BenchActionIn,
    BenchActionOut,
    BenchConsultantOut,
    BenchListOut,
    DashboardOut,
    MyDayOut,
    TargetIn,
)
from app.modules.candidates.models import BenchStatus, TaxTerm, WorkAuthorization

router = APIRouter(tags=["bench"])


@router.get("/bench")
def list_bench(
    tenant: Tenant,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[list[BenchStatus], Query()] = [],  # noqa: B006 (FastAPI copies it)
    visa: Annotated[list[WorkAuthorization], Query()] = [],  # noqa: B006
    owner: Annotated[str | None, Query(max_length=40)] = None,
    tax_term: TaxTerm | None = None,
    remote_only: bool | None = None,
    min_days: Annotated[int | None, Query(ge=0, le=3650)] = None,
    sort: service.Sort = "days",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> BenchListOut:
    filters = service.BenchFilters(
        q=q,
        status=status,
        visa=visa,
        owner=owner,
        tax_term=tax_term,
        remote_only=remote_only,
        min_days=min_days,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    result = service.list_bench(tenant, filters)
    return BenchListOut(
        items=[BenchConsultantOut.model_validate(c) for c in result.items],
        total=result.total,
        counts=result.counts,
    )


@router.post("/bench/actions")
def bench_action(data: BenchActionIn, tenant: Tenant) -> BenchActionOut:
    result = service.apply_action(tenant, data)
    return BenchActionOut(
        updated=result.updated, unchanged=result.unchanged, not_found=result.not_found
    )


@router.get("/bench/my-day")
def bench_my_day(tenant: Tenant) -> MyDayOut:
    return my_day.build(tenant)


@router.patch("/bench/my-day/target")
def set_my_day_target(data: TargetIn, tenant: TenantAdmin) -> MyDayOut:
    return my_day.set_target(tenant, data.target)


@router.get("/bench/dashboard")
def bench_dashboard(tenant: Tenant, days: dashboard.Period = dashboard.Period.WEEK) -> DashboardOut:
    return DashboardOut.model_validate(dashboard.build(tenant.db, days=days))


@router.get("/bench/dashboard.csv", response_class=Response)
def bench_dashboard_csv(tenant: Tenant, days: dashboard.Period = dashboard.Period.WEEK) -> Response:
    data = dashboard.to_rows_csv(dashboard.build(tenant.db, days=days))
    return csv_response(data, f"bench-{int(days)}-days.csv")
