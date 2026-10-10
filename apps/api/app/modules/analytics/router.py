import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from app.core.csv_export import csv_response
from app.core.errors import PermissionDeniedError
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.analytics import exports, filters, service
from app.modules.analytics.schemas import AgencyDashboardOut, MyViewOut
from app.modules.auth.access import recruitment_only

# The recruiting funnel: every route needs Recruitment (and a role that may use it).
router = APIRouter(prefix="/analytics", tags=["analytics"], dependencies=[recruitment_only])


@dataclass(frozen=True)
class Params:
    """The filters every endpoint takes. Days are UTC; the default is the last 30 days."""

    first: date | None
    last: date | None
    recruiter_id: uuid.UUID | None
    client_id: uuid.UUID | None
    job_id: uuid.UUID | None

    def resolve(self, recruiter_id: uuid.UUID | None) -> filters.Filters:
        return filters.resolve(
            self.first,
            self.last,
            recruiter_id=recruiter_id,
            client_id=self.client_id,
            job_id=self.job_id,
        )


def _params(
    first: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    recruiter_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
) -> Params:
    return Params(first, to, recruiter_id, client_id, job_id)


Filter = Annotated[Params, Depends(_params)]


def _whose(tenant: Tenant, asked: uuid.UUID | None) -> uuid.UUID:
    """The recruiter a personal view is about: yourself, or anyone when you're an owner or admin."""
    if asked is None or asked == tenant.user_id:
        return tenant.user_id
    if not tenant.is_admin:
        raise PermissionDeniedError("You can only see your own numbers.")
    return asked


@router.get("/dashboard")
def agency_dashboard(tenant: TenantAdmin, params: Filter) -> AgencyDashboardOut:
    return service.agency_dashboard(tenant.db, params.resolve(params.recruiter_id))


@router.get("/me")
def my_view(tenant: Tenant, params: Filter) -> MyViewOut:
    recruiter = _whose(tenant, params.recruiter_id)
    return service.recruiter_view(tenant.db, params.resolve(recruiter))


@router.get("/export.csv", response_class=Response)
def export_table(
    tenant: Tenant,
    params: Filter,
    table: Annotated[str, Query(max_length=40)],
    view: Literal["agency", "me"] = "agency",
) -> Response:
    if view == "agency":
        if not tenant.is_admin:
            raise PermissionDeniedError("You don't have permission to do that.")
        data = service.agency_dashboard(tenant.db, params.resolve(params.recruiter_id), full=True)
        tables = exports.AGENCY_TABLES
    else:
        data = service.recruiter_view(
            tenant.db, params.resolve(_whose(tenant, params.recruiter_id)), full=True
        )
        tables = exports.MY_TABLES
    return csv_response(exports.table_csv(tables, table, data), exports.filename(view, table, data))
