import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant, TenantAdmin
from app.modules.candidates.models import WorkAuthorization
from app.modules.jobs.models import JobOrder, RemoteType
from app.modules.requirements import feed, gate, service
from app.modules.requirements.gate_settings import BenchGateSettings
from app.modules.requirements.schemas import (
    GateSettingsIn,
    RequirementDetailOut,
    RequirementFeedOut,
    RequirementGroupOut,
    RequirementOut,
    RequirementPasteIn,
    RequirementUpdateIn,
)

router = APIRouter(tags=["requirements"])


def _detail(tenant: Tenant, job: JobOrder) -> RequirementDetailOut:
    open_now = job.status in service.OPEN_STATUSES and (
        job.expires_at is None or job.expires_at > datetime.now(UTC)
    )
    return RequirementDetailOut.model_validate(job).model_copy(
        update={
            "is_open": open_now,
            "also_posted_by": [
                RequirementOut.model_validate(other) for other in service.group_members(tenant, job)
            ],
        }
    )


@router.get("/requirements")
def requirement_feed(
    tenant: Tenant,
    q: Annotated[str | None, Query(max_length=200)] = None,
    c2c: Literal["only", "include_unknown", "all"] = "only",
    skill: Annotated[list[str], Query(max_length=10)] = [],  # noqa: B006 (FastAPI copies it)
    visa: WorkAuthorization | None = None,
    rate_min: Annotated[Decimal | None, Query(ge=0, lt=10_000)] = None,
    location: Annotated[str | None, Query(max_length=100)] = None,
    remote: Annotated[list[RemoteType], Query()] = [],  # noqa: B006
    posted_within_days: Annotated[int | None, Query(ge=1, le=90)] = None,
    vendor_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
    include_expired: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> RequirementFeedOut:
    """C2C requirements, one entry per role (the same role from several vendors is grouped).
    C2C only by default; W2-only and no-C2C roles never show under "only"."""
    filters = feed.FeedFilters(
        q=q,
        c2c=c2c,
        skills=[s for s in skill if s.strip()][:10],
        visa=visa.value if visa else None,
        rate_min=rate_min,
        location=location,
        remote=remote,
        posted_within_days=posted_within_days,
        vendor_id=vendor_id,
        source_id=source_id,
        include_expired=include_expired,
        limit=limit,
        offset=offset,
    )
    groups, total = feed.feed(tenant, filters)
    return RequirementFeedOut(
        groups=[
            RequirementGroupOut(
                group_id=group.group_id,
                items=[RequirementOut.model_validate(job) for job in group.items],
            )
            for group in groups
        ],
        total=total,
    )


@router.post("/requirements/intake/paste", status_code=201)
def paste_requirement(data: RequirementPasteIn, tenant: Tenant) -> RequirementDetailOut:
    return _detail(tenant, service.paste_requirement(tenant, data))


@router.get("/requirements/{job_id}")
def get_requirement(job_id: uuid.UUID, tenant: Tenant) -> RequirementDetailOut:
    return _detail(tenant, service.get_requirement(tenant, job_id))


@router.patch("/requirements/{job_id}")
def update_requirement(
    job_id: uuid.UUID, data: RequirementUpdateIn, tenant: Tenant
) -> RequirementDetailOut:
    return _detail(tenant, service.update_requirement(tenant, job_id, data))


@router.post("/requirements/{job_id}/ungroup")
def ungroup_requirement(job_id: uuid.UUID, tenant: Tenant) -> RequirementDetailOut:
    return _detail(tenant, service.ungroup(tenant, job_id))


@router.get("/requirements/gate/settings")
def get_gate_settings(tenant: Tenant) -> BenchGateSettings:
    return gate.settings_view(tenant)


@router.patch("/requirements/gate/settings")
def update_gate_settings(data: GateSettingsIn, tenant: TenantAdmin) -> BenchGateSettings:
    return gate.update_settings(tenant, data.model_dump(exclude_unset=True))
