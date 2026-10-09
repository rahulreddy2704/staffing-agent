"""Who may use the Recruitment features (jobs, outreach, inbox, pre-screen, submittals).

Use `recruitment_only` as a route dependency: `@router.get(..., dependencies=[recruitment_only])`.
Routes that serve both recruiting and Bench Sales (a requirement is a job order of another
kind) use `job_scope` / `match_scope`, which only ask for Recruitment when the job is a client's
job order. Public routes (candidate links, webhooks, unsubscribe) stay open on purpose: a
candidate can always opt out or finish a screen they were sent.
"""

import uuid

from fastapi import Depends
from sqlalchemy import select

from app.core.errors import PermissionDeniedError
from app.core.security import Role
from app.core.tenancy import Tenant, TenantContext, tenant_session
from app.modules.auth.models import Agency
from app.modules.hotlists.models import HotlistItem
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.matching.models import Match
from app.modules.preparation.models import TailoredResume, Verification
from app.modules.submissions.models import Submission


def recruitment_enabled_for(agency_id: uuid.UUID) -> bool:
    """For background tasks, which have no request: is Recruitment on for this agency?"""
    with tenant_session(agency_id) as db:
        agency = db.get(Agency, agency_id)
        return agency is not None and agency.recruitment_enabled


def _recruiting_refusal(tenant: Tenant) -> str | None:
    if tenant.role is Role.BENCH_SALES:
        return "Your role can't use the recruiting features."
    agency = tenant.db.get(Agency, tenant.agency_id)
    if agency is None or not agency.recruitment_enabled:
        return "Recruitment is turned off for this agency."
    return None


def recruiting_allowed(tenant: TenantContext) -> bool:
    """For lists shared with Bench Sales: may this user also see client job orders' rows?"""
    return _recruiting_refusal(tenant) is None


def require_recruitment(tenant: Tenant) -> TenantContext:
    refusal = _recruiting_refusal(tenant)
    if refusal:
        raise PermissionDeniedError(refusal)
    return tenant


recruitment_only = Depends(require_recruitment)


def job_scope(job_id: uuid.UUID, tenant: Tenant) -> TenantContext:
    kind = tenant.db.scalar(select(JobOrder.kind).where(JobOrder.id == job_id))
    if kind is JobKind.CLIENT_JOB_ORDER:
        require_recruitment(tenant)
    return tenant


def match_scope(match_id: uuid.UUID, tenant: Tenant) -> TenantContext:
    kind = tenant.db.scalar(
        select(JobOrder.kind).join(Match, Match.job_id == JobOrder.id).where(Match.id == match_id)
    )
    if kind is JobKind.CLIENT_JOB_ORDER:
        require_recruitment(tenant)
    return tenant


def _scope_by_job_of(
    tenant: TenantContext,
    model: type[Submission] | type[TailoredResume] | type[Verification] | type[HotlistItem],
    row_id: uuid.UUID,
) -> TenantContext:
    kind = tenant.db.scalar(
        select(JobOrder.kind).join(model, model.job_id == JobOrder.id).where(model.id == row_id)
    )
    if kind is JobKind.CLIENT_JOB_ORDER:
        require_recruitment(tenant)
    return tenant


def submission_scope(submission_id: uuid.UUID, tenant: Tenant) -> TenantContext:
    return _scope_by_job_of(tenant, Submission, submission_id)


def tailored_scope(tailored_id: uuid.UUID, tenant: Tenant) -> TenantContext:
    return _scope_by_job_of(tenant, TailoredResume, tailored_id)


def hotlist_item_scope(item_id: uuid.UUID, tenant: Tenant) -> TenantContext:
    return _scope_by_job_of(tenant, HotlistItem, item_id)


def verification_scope(verification_id: uuid.UUID, tenant: Tenant) -> TenantContext:
    return _scope_by_job_of(tenant, Verification, verification_id)


in_job_scope = Depends(job_scope)
in_match_scope = Depends(match_scope)
in_submission_scope = Depends(submission_scope)
in_tailored_scope = Depends(tailored_scope)
in_verification_scope = Depends(verification_scope)
in_hotlist_item_scope = Depends(hotlist_item_scope)
