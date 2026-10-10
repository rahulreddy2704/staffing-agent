import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant
from app.modules.auth.access import in_job_scope, in_match_scope
from app.modules.matching import service
from app.modules.matching.models import MatchStatus
from app.modules.matching.schemas import (
    MatchContactIn,
    MatchCounts,
    MatchListOut,
    MatchOut,
    MatchRunOut,
    MatchUpdateIn,
)
from app.modules.nudges.timeline import ghosting_reasons

router = APIRouter(tags=["matching"])


@router.get("/jobs/{job_id}/matches", dependencies=[in_job_scope])
def list_matches(
    job_id: uuid.UUID,
    tenant: Tenant,
    status: Annotated[list[MatchStatus], Query(max_length=5)] = [],  # noqa: B006
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> MatchListOut:
    result = service.list_matches(tenant, job_id, statuses=status, limit=limit, offset=offset)
    ghosting = ghosting_reasons(tenant.db, job_id)
    return MatchListOut(
        run=MatchRunOut.model_validate(result.run) if result.run else None,
        stale=result.stale,
        counts=MatchCounts(**result.counts),
        items=[
            MatchOut.build(match).model_copy(
                update={"ghosting_risk": ghosting.get(match.candidate_id)}
            )
            for match in result.items
        ],
        total=result.total,
    )


@router.post("/jobs/{job_id}/matches/run", dependencies=[in_job_scope], status_code=202)
def run_matching(job_id: uuid.UUID, tenant: Tenant) -> MatchRunOut:
    return MatchRunOut.model_validate(service.request_run(tenant, job_id))


@router.patch("/matches/{match_id}", dependencies=[in_match_scope])
def update_match(match_id: uuid.UUID, data: MatchUpdateIn, tenant: Tenant) -> MatchOut:
    return MatchOut.build(service.update_match(tenant, match_id, data))


@router.post("/matches/{match_id}/contacted", dependencies=[in_match_scope])
def mark_contacted(match_id: uuid.UUID, data: MatchContactIn, tenant: Tenant) -> MatchOut:
    return MatchOut.build(service.mark_contacted(tenant, match_id, data))
