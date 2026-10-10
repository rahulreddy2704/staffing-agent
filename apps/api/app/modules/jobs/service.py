"""Job orders: intake by paste or form, the list, edits, activation and status. No HTTP here.

Parsing runs in a task (pipeline.py); intake by email is in intake.py.
"""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import Select, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.db import run_after_commit
from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events import service as events
from app.events.activity import log_activity
from app.events.actor import Actor
from app.events.models import Activity
from app.modules.auth.models import Agency, User
from app.modules.candidates import normalize
from app.modules.clients.models import Client
from app.modules.jobs.models import (
    JobIntakeEmail,
    JobKind,
    JobOrder,
    JobPriority,
    JobSource,
    JobStatus,
    ParseStatus,
    RemoteType,
)
from app.modules.jobs.schemas import JobCreateIn, JobPasteIn, JobUpdateIn
from app.modules.matching import service as matching
from app.modules.matching.models import RunTrigger
from app.modules.nudges import timeline as nudges

# A queued parse whose task was lost (e.g. the broker restarted) can be re-run after this.
STUCK_AFTER = timedelta(minutes=15)

# Fields a parse fills in. A recruiter's edit to one locks it against re-parses.
PARSED_FIELDS = frozenset(
    {
        "title", "must_have_skills", "nice_to_have_skills", "min_years_experience", "city",
        "state", "country", "remote_type", "employment_type", "duration_text", "start_date",
        "openings", "bill_rate", "pay_rate_min", "pay_rate_max", "rate_unit",
        "work_auth_allowed", "c2c_allowed", "interview_process", "client_id",
    }
)  # fmt: skip

# Status changes a PATCH may make. draft -> active goes through activate().
TRANSITIONS: dict[JobStatus, set[JobStatus]] = {
    JobStatus.DRAFT: {JobStatus.CLOSED},
    JobStatus.ACTIVE: {JobStatus.ON_HOLD, JobStatus.FILLED, JobStatus.CLOSED},
    JobStatus.ON_HOLD: {JobStatus.ACTIVE, JobStatus.FILLED, JobStatus.CLOSED},
    JobStatus.FILLED: set(),
    JobStatus.CLOSED: set(),
}


@dataclass
class JobFilters:
    q: str | None = None
    status: list[JobStatus] = field(default_factory=list)
    priority: list[JobPriority] = field(default_factory=list)
    owner: str | None = None  # a user id, "me" or "unassigned"
    client_id: uuid.UUID | None = None
    # Vendor requirements (BS2) have their own feed; the jobs list shows client job orders.
    kind: JobKind = JobKind.CLIENT_JOB_ORDER
    sort: str = "received"
    limit: int = 25
    offset: int = 0


def _now() -> datetime:
    return datetime.now(UTC)


def enqueue_parse(db: Session, agency_id: uuid.UUID, job_id: uuid.UUID) -> None:
    from app.modules.jobs.tasks import parse_job

    args = (str(agency_id), str(job_id))
    run_after_commit(db, lambda: parse_job.delay(*args))


def _locked(job_id: uuid.UUID) -> Select[tuple[JobOrder]]:
    """Lock the job and re-read it: a task may have changed it since this session loaded it."""
    return (
        select(JobOrder)
        .where(JobOrder.id == job_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _with_refs(stmt: Select[Any]) -> Select[Any]:
    return stmt.options(selectinload(JobOrder.client), selectinload(JobOrder.owner))


def _check_refs(db: Session, client_id: uuid.UUID | None, owner_user_id: uuid.UUID | None) -> None:
    if client_id is not None and db.get(Client, client_id) is None:
        raise DomainError("That client doesn't exist.")
    if owner_user_id is not None:
        owner = db.get(User, owner_user_id)
        if owner is None or not owner.is_active:
            raise DomainError("The owner must be an active team member.")


def _check_rates(job: JobOrder) -> None:
    has_rate = any(v is not None for v in (job.bill_rate, job.pay_rate_min, job.pay_rate_max))
    if has_rate and job.rate_unit is None:
        raise DomainError("Say whether the rates are per hour or per year.")
    low, high = job.pay_rate_min, job.pay_rate_max
    if low is not None and high is not None and low > high:
        raise DomainError("The minimum pay rate is above the maximum.")


def _clean(name: str, value: Any) -> Any:
    if isinstance(value, StrEnum):  # a StrEnum is a str; keep it as the enum
        return value
    if name == "state":
        return normalize.normalize_state(value)
    if name == "country":
        return normalize.normalize_country(value)
    if name == "work_auth_allowed":
        return sorted({str(v) for v in value or []})
    if isinstance(value, str):
        return normalize.clean_text(value) if name != "description_raw" else (value.strip() or None)
    return value


def create_manual(tenant: TenantContext, data: JobCreateIn) -> JobOrder:
    db = tenant.db
    values = {name: _clean(name, getattr(data, name)) for name in data.model_fields_set}
    values.setdefault("owner_user_id", tenant.user_id)
    _check_refs(db, values.get("client_id"), values.get("owner_user_id"))
    job = JobOrder(id=uuid.uuid4(), source=JobSource.MANUAL, status=JobStatus.DRAFT)
    for name, value in values.items():
        if value is not None:
            setattr(job, name, value)
    job.received_at = values.get("received_at") or _now()
    # Everything typed in is the recruiter's; a later parse of the description won't change it.
    job.edited_fields = sorted(PARSED_FIELDS & set(values))
    _check_rates(job)
    db.add(job)
    log_activity(
        db,
        actor=tenant.actor,
        action="job.created",
        entity_type="job",
        entity_id=job.id,
        metadata={"via": "manual", "title": job.title},
    )
    db.commit()
    return job


def create_from_paste(tenant: TenantContext, data: JobPasteIn) -> JobOrder:
    db = tenant.db
    _check_refs(db, data.client_id, None)
    job = JobOrder(
        id=uuid.uuid4(),
        source=JobSource.PASTE,
        status=JobStatus.DRAFT,
        priority=data.priority,
        client_id=data.client_id,
        owner_user_id=tenant.user_id,
        description_raw=data.text,
        parse_status=ParseStatus.QUEUED,
        received_at=_now(),
        edited_fields=["client_id"] if data.client_id else [],
    )
    db.add(job)
    log_activity(
        db,
        actor=tenant.actor,
        action="job.created",
        entity_type="job",
        entity_id=job.id,
        metadata={"via": "paste"},
    )
    enqueue_parse(db, tenant.agency_id, job.id)
    db.commit()
    return job


def _filtered(filters: JobFilters, user_id: uuid.UUID) -> Select[tuple[JobOrder]]:
    stmt = select(JobOrder).where(JobOrder.kind == filters.kind)
    q = normalize.clean_text(filters.q, 200)
    if q:
        client_ids = select(Client.id).where(Client.name.icontains(q, autoescape=True))
        stmt = stmt.where(
            or_(
                JobOrder.search_vector.op("@@")(func.websearch_to_tsquery("english", q)),
                JobOrder.search_vector.op("@@")(func.websearch_to_tsquery("simple", q)),
                JobOrder.client_id.in_(client_ids),
            )
        )
    if filters.status:
        stmt = stmt.where(JobOrder.status.in_(filters.status))
    if filters.priority:
        stmt = stmt.where(JobOrder.priority.in_(filters.priority))
    if filters.owner == "me":
        stmt = stmt.where(JobOrder.owner_user_id == user_id)
    elif filters.owner == "unassigned":
        stmt = stmt.where(JobOrder.owner_user_id.is_(None))
    elif filters.owner:
        try:
            stmt = stmt.where(JobOrder.owner_user_id == uuid.UUID(filters.owner))
        except ValueError:
            raise DomainError("owner must be a user id, 'me' or 'unassigned'.") from None
    if filters.client_id:
        stmt = stmt.where(JobOrder.client_id == filters.client_id)
    return stmt


_PRIORITY_RANK = case(
    {"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=JobOrder.priority, else_=4
)


def list_jobs(tenant: TenantContext, filters: JobFilters) -> tuple[list[JobOrder], int]:
    stmt = _filtered(filters, tenant.user_id)
    total = tenant.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if filters.sort == "priority":
        stmt = stmt.order_by(_PRIORITY_RANK, JobOrder.received_at.desc(), JobOrder.id)
    elif filters.sort == "updated":
        stmt = stmt.order_by(JobOrder.updated_at.desc(), JobOrder.id)
    else:
        stmt = stmt.order_by(JobOrder.received_at.desc(), JobOrder.id)
    items = tenant.db.scalars(_with_refs(stmt).limit(filters.limit).offset(filters.offset))
    return list(items), total


def get_job(tenant: TenantContext, job_id: uuid.UUID) -> JobOrder:
    job = tenant.db.scalar(_with_refs(select(JobOrder).where(JobOrder.id == job_id)))
    if job is None:
        raise NotFoundError("Job not found.")
    return job


def intake_email(tenant: TenantContext, job_id: uuid.UUID) -> JobIntakeEmail | None:
    return tenant.db.scalar(select(JobIntakeEmail).where(JobIntakeEmail.job_id == job_id))


def activation_problems(job: JobOrder) -> list[str]:
    problems = []
    if job.parse_status is ParseStatus.QUEUED:
        problems.append("Wait for the job order to finish parsing.")
    if not job.title:
        problems.append("Add a job title.")
    if not job.must_have_skills:
        problems.append("Add at least one must-have skill.")
    if job.remote_type is None:
        problems.append("Say whether the job is onsite, hybrid or remote.")
    elif job.remote_type is not RemoteType.REMOTE and not (job.city or job.state):
        problems.append("Add the work location.")
    return problems


def update_job(tenant: TenantContext, job_id: uuid.UUID, data: JobUpdateIn) -> JobOrder:
    db = tenant.db
    job = db.scalar(_locked(job_id))
    if job is None:
        raise NotFoundError("Job not found.")
    values = {name: _clean(name, getattr(data, name)) for name in data.model_fields_set}
    new_status = values.pop("status", None)
    if "title" in values and not values["title"]:
        raise DomainError("A job needs a title.")
    if "openings" in values and values["openings"] is None:
        values["openings"] = 1
    for name in ("must_have_skills", "nice_to_have_skills", "work_auth_allowed"):
        if name in values and values[name] is None:
            values[name] = []
    _check_refs(db, values.get("client_id"), values.get("owner_user_id"))
    changed = [name for name, value in values.items() if getattr(job, name) != value]
    for name in changed:
        setattr(job, name, values[name])
    _check_rates(job)
    if changed:
        job.edited_fields = sorted(set(job.edited_fields or []) | (PARSED_FIELDS & set(changed)))
        log_activity(
            db,
            actor=tenant.actor,
            action="job.updated",
            entity_type="job",
            entity_id=job.id,
            metadata={"fields": sorted(changed)},
        )
    if new_status is not None and new_status is not job.status:
        _change_status(tenant, job, new_status)
    if changed or new_status is not None:
        db.commit()
    return get_job(tenant, job.id)


def _change_status(tenant: TenantContext, job: JobOrder, status: JobStatus) -> None:
    if status not in TRANSITIONS[job.status]:
        if status is JobStatus.ACTIVE and job.status is JobStatus.DRAFT:
            raise DomainError(
                "Activate a draft with the Activate action, which checks it's complete."
            )
        raise ConflictError(
            f"A {job.status.value.replace('_', ' ')} job can't become {status.value}."
        )
    previous = job.status
    job.status = status
    if status in (JobStatus.FILLED, JobStatus.CLOSED):
        job.closed_at = _now()
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="job.status_changed",
        entity_type="job",
        entity_id=job.id,
        metadata={"from": previous, "to": status},
    )
    if status is JobStatus.ACTIVE:
        # Back from on hold: candidates may have changed while it waited.
        matching.queue_run(
            tenant.db,
            agency_id=tenant.agency_id,
            job=job,
            trigger=RunTrigger.REACTIVATION,
            actor=Actor.system(),
        )


def activate_job(tenant: TenantContext, job_id: uuid.UUID) -> JobOrder:
    db = tenant.db
    job = db.scalar(_locked(job_id))
    if job is None:
        raise NotFoundError("Job not found.")
    if job.status is not JobStatus.DRAFT:
        raise ConflictError("Only a draft can be activated.")
    problems = activation_problems(job)
    if problems:
        raise DomainError(" ".join(problems))
    job.status = JobStatus.ACTIVE
    job.activated_at = _now()
    if job.owner_user_id is None:
        job.owner_user_id = tenant.user_id
    log_activity(
        db,
        actor=tenant.actor,
        action="job.activated",
        entity_type="job",
        entity_id=job.id,
        metadata={"title": job.title},
    )
    matching.queue_run(
        db, agency_id=tenant.agency_id, job=job, trigger=RunTrigger.ACTIVATION, actor=Actor.system()
    )
    db.commit()
    return get_job(tenant, job.id)


def reparse_job(tenant: TenantContext, job_id: uuid.UUID) -> JobOrder:
    db = tenant.db
    job = db.scalar(_locked(job_id))
    if job is None:
        raise NotFoundError("Job not found.")
    if not job.description_raw:
        raise DomainError("There's no job description to parse. Paste one first.")
    if job.parse_status is ParseStatus.QUEUED and job.updated_at > _now() - STUCK_AFTER:
        raise ConflictError("This job order is already being parsed.")
    job.parse_status = ParseStatus.QUEUED
    job.parse_error = None
    log_activity(
        db,
        actor=tenant.actor,
        action="job.reparse_requested",
        entity_type="job",
        entity_id=job.id,
        metadata={},
    )
    enqueue_parse(db, tenant.agency_id, job.id)
    db.commit()
    return get_job(tenant, job.id)


def job_activity(
    tenant: TenantContext, job_id: uuid.UUID, *, limit: int, before_id: uuid.UUID | None
) -> list[tuple[Activity, str | None]]:
    get_job(tenant, job_id)
    return events.list_activities(
        tenant.db,
        is_admin=tenant.is_admin,
        limit=limit,
        before_id=before_id,
        entities=[
            ("job", job_id),
            *matching.job_run_entities(tenant.db, job_id),
            *nudges.job_entities(tenant.db, job_id),
        ],
    )


# --- The agency's forwarding address ----------------------------------------------------------


def intake_address(agency: Agency) -> str:
    return f"jobs+{agency.inbound_email_token}@{get_settings().inbound_email_domain}"


def get_intake_address(tenant: TenantContext) -> tuple[str, bool]:
    agency = tenant.db.get(Agency, tenant.agency_id)
    if agency is None:
        raise NotFoundError("Agency not found.")
    return intake_address(agency), get_settings().inbound_webhook_secret is not None


def rotate_intake_address(tenant: TenantContext) -> tuple[str, bool]:
    """A new address; mail to the old one is ignored from now on."""
    agency = tenant.db.get(Agency, tenant.agency_id)
    if agency is None:
        raise NotFoundError("Agency not found.")
    agency.inbound_email_token = secrets.token_hex(16)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="intake_address.rotated",
        entity_type="agency",
        entity_id=agency.id,
        metadata={},
    )
    tenant.db.commit()
    return get_intake_address(tenant)
