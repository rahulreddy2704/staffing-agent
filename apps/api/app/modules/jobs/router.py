import hmac
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.tenancy import Tenant, TenantAdmin
from app.events.schemas import ActivityListOut, ActivityOut
from app.modules.auth.access import in_job_scope, recruitment_only, require_recruitment
from app.modules.integrations.inbound_email import MAX_ATTACHMENTS, parse_sendgrid
from app.modules.jobs import intake, service
from app.modules.jobs.models import JobKind, JobOrder, JobPriority, JobStatus
from app.modules.jobs.schemas import (
    IntakeAddressOut,
    IntakeEmailOut,
    JobCreateIn,
    JobDetailOut,
    JobListItem,
    JobListOut,
    JobPasteIn,
    JobUpdateIn,
)
from app.modules.outreach import inbound as outreach_inbound
from app.modules.outreach.addresses import is_outreach_email

router = APIRouter()

# The inbound webhook's body limit is set in app/main.py (SendGrid messages are at most 30 MB).
MAX_INBOUND_REQUEST_BYTES = 31 * 1024 * 1024


def _detail(tenant: Tenant, job: JobOrder) -> JobDetailOut:
    email = service.intake_email(tenant, job.id)
    suggested = None
    if job.client_id is None and job.parsed_json:
        suggested = job.parsed_json.get("client_name")
    return JobDetailOut.model_validate(job).model_copy(
        update={
            "suggested_client_name": suggested,
            "intake_email": IntakeEmailOut.model_validate(email) if email else None,
            "activation_problems": (
                service.activation_problems(job) if job.status is JobStatus.DRAFT else []
            ),
        }
    )


@router.get("/jobs", tags=["jobs"])
def list_jobs(
    tenant: Tenant,
    q: Annotated[str | None, Query(max_length=200)] = None,
    status: Annotated[list[JobStatus], Query()] = [],  # noqa: B006 (FastAPI copies it)
    priority: Annotated[list[JobPriority], Query()] = [],  # noqa: B006
    owner: Annotated[str | None, Query(max_length=40)] = None,
    client_id: uuid.UUID | None = None,
    kind: JobKind = JobKind.CLIENT_JOB_ORDER,
    sort: Literal["received", "priority", "updated"] = "received",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> JobListOut:
    if kind is JobKind.CLIENT_JOB_ORDER:  # requirements are Bench Sales, so they need no switch
        require_recruitment(tenant)
    filters = service.JobFilters(
        q=q,
        status=status,
        priority=priority,
        owner=owner,
        client_id=client_id,
        kind=kind,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    items, total = service.list_jobs(tenant, filters)
    return JobListOut(items=[JobListItem.model_validate(job) for job in items], total=total)


@router.post("/jobs", dependencies=[recruitment_only], status_code=201, tags=["jobs"])
def create_job(data: JobCreateIn, tenant: Tenant) -> JobDetailOut:
    job = service.create_manual(tenant, data)
    return _detail(tenant, service.get_job(tenant, job.id))


@router.post("/jobs/intake/paste", dependencies=[recruitment_only], status_code=201, tags=["jobs"])
def paste_job(data: JobPasteIn, tenant: Tenant) -> JobDetailOut:
    job = service.create_from_paste(tenant, data)
    return _detail(tenant, service.get_job(tenant, job.id))


@router.get("/jobs/{job_id}", dependencies=[in_job_scope], tags=["jobs"])
def get_job(job_id: uuid.UUID, tenant: Tenant) -> JobDetailOut:
    return _detail(tenant, service.get_job(tenant, job_id))


@router.patch("/jobs/{job_id}", dependencies=[in_job_scope], tags=["jobs"])
def update_job(job_id: uuid.UUID, data: JobUpdateIn, tenant: Tenant) -> JobDetailOut:
    return _detail(tenant, service.update_job(tenant, job_id, data))


@router.post("/jobs/{job_id}/activate", dependencies=[in_job_scope], tags=["jobs"])
def activate_job(job_id: uuid.UUID, tenant: Tenant) -> JobDetailOut:
    return _detail(tenant, service.activate_job(tenant, job_id))


@router.post("/jobs/{job_id}/reparse", dependencies=[in_job_scope], tags=["jobs"])
def reparse_job(job_id: uuid.UUID, tenant: Tenant) -> JobDetailOut:
    return _detail(tenant, service.reparse_job(tenant, job_id))


@router.get("/jobs/{job_id}/activity", dependencies=[in_job_scope], tags=["jobs"])
def job_activity(
    job_id: uuid.UUID,
    tenant: Tenant,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    before_id: uuid.UUID | None = None,
) -> ActivityListOut:
    rows = service.job_activity(tenant, job_id, limit=limit, before_id=before_id)
    return ActivityListOut(items=[ActivityOut.from_row(activity, name) for activity, name in rows])


@router.get("/intake-address", dependencies=[recruitment_only], tags=["jobs"])
def get_intake_address(tenant: Tenant) -> IntakeAddressOut:
    address, enabled = service.get_intake_address(tenant)
    return IntakeAddressOut(address=address, enabled=enabled)


@router.post("/intake-address/rotate", dependencies=[recruitment_only], tags=["jobs"])
def rotate_intake_address(tenant: TenantAdmin) -> IntakeAddressOut:
    address, enabled = service.rotate_intake_address(tenant)
    return IntakeAddressOut(address=address, enabled=enabled)


@router.post("/inbound/email/{secret}", tags=["inbound"])
async def inbound_email(secret: str, request: Request) -> JSONResponse:
    """SendGrid Inbound Parse webhook (public: SendGrid can't sign in). The path secret proves
    the call comes from our SendGrid configuration."""
    configured = get_settings().inbound_webhook_secret
    if configured is None or not hmac.compare_digest(
        secret.encode(), configured.get_secret_value().encode()
    ):
        raise NotFoundError("Not found.")
    form = await request.form(
        max_files=MAX_ATTACHMENTS, max_fields=100, max_part_size=10 * 1024 * 1024
    )
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, str, bytes]] = {}
    for name, value in form.multi_items():
        if isinstance(value, UploadFile):
            files[name] = (value.filename or name, value.content_type or "", await value.read())
        else:
            fields[name] = value
    await form.close()
    email = parse_sendgrid(fields, files)
    # Replies to outreach and mailto unsubscribes (C4) arrive at the same inbound domain.
    if is_outreach_email(email):
        outcome = await run_in_threadpool(outreach_inbound.receive_email, email)
        return JSONResponse({"status": outcome.value})
    outcome = await run_in_threadpool(intake.receive, email)
    # Always 200 for a well-formed delivery, so SendGrid doesn't retry what we chose to drop.
    return JSONResponse({"status": outcome.value})
