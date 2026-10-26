"""Consultant confirmation (mockup C): the four points, answered by the recruiter from the vendor's
reply or by the consultant on a link. The checklist is built only from what's on the requirement
and the consultant's record, so nothing is invented.

The app sends nothing: the recruiter copies the link into their own text or email and clicks
"Sent". Ready means all four points are answered and none is negotiating. It informs the
recruiter; it doesn't gate Apply.
"""

import re
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext, cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate, RateUnit
from app.modules.confirmations.models import Answer, ConsultantConfirmation
from app.modules.confirmations.schemas import (
    ITEM_KEYS,
    AnswersIn,
    ChecklistItem,
    ConfirmationListOut,
    ConfirmationOut,
    PublicConfirmationOut,
)
from app.modules.jobs.models import JobOrder, RemoteType
from app.modules.vendor_contacts import service as vendor_contacts


def _now() -> datetime:
    return datetime.now(UTC)


def _money(amount) -> str:
    return f"${amount:,.2f}".removesuffix(".00")


def labels(job: JobOrder) -> dict[str, str]:
    """The four questions, worded from the requirement. A value that isn't on file is left out."""
    place = ", ".join(part for part in (job.city, job.state) if part)
    location = f"Location: {place}" if place else "Location"
    if job.remote_type == RemoteType.HYBRID:
        location += " (hybrid)"
    work_type = f"Work type: {job.remote_type.value}" if job.remote_type else "Work type"
    if job.pay_rate_min is not None or job.pay_rate_max is not None:
        unit = "/hr" if job.rate_unit == RateUnit.HOUR else "/yr" if job.rate_unit else ""
        low = _money(job.pay_rate_min) if job.pay_rate_min is not None else None
        high = _money(job.pay_rate_max) if job.pay_rate_max is not None else None
        pay = (
            f"Pay rate: {low} to {high}{unit}" if low and high else f"Pay rate: {low or high}{unit}"
        )
    else:
        pay = "Pay rate"
    availability = (
        f"Availability: starts {job.start_date.isoformat()}" if job.start_date else "Availability"
    )
    return {
        "location": location,
        "work_type": work_type,
        "pay_rate": pay,
        "availability": availability,
    }


def _items(row: ConsultantConfirmation, job: JobOrder) -> list[ChecklistItem]:
    text = labels(job)
    return [ChecklistItem(key=key, label=text[key], answer=getattr(row, key)) for key in ITEM_KEYS]


def ready(row: ConsultantConfirmation) -> bool:
    answers = [getattr(row, key) for key in ITEM_KEYS]
    return all(answer is not None for answer in answers) and Answer.NEGOTIATING not in answers


def _out(db, row: ConsultantConfirmation, job: JobOrder) -> ConfirmationOut:
    candidate = db.get(Candidate, row.candidate_id)
    return ConfirmationOut(
        id=row.id,
        job_id=row.job_id,
        candidate_id=row.candidate_id,
        candidate_name=candidate.full_name if candidate else "Consultant",
        link_url=f"{get_settings().web_app_url.rstrip('/')}/confirm/{row.token}",
        items=_items(row, job),
        notes=row.notes,
        ready=ready(row),
        sent_at=row.sent_at,
        answered_at=row.answered_at,
    )


def _by_id(db, confirmation_id: uuid.UUID) -> ConsultantConfirmation:
    row = db.get(ConsultantConfirmation, confirmation_id)
    if row is None:
        raise NotFoundError("Confirmation not found.")
    return row


def list_for_job(tenant: TenantContext, job_id: uuid.UUID) -> ConfirmationListOut:
    job = vendor_contacts.requirement(tenant, job_id)
    rows = tenant.db.scalars(
        select(ConsultantConfirmation)
        .where(ConsultantConfirmation.job_id == job.id)
        .order_by(ConsultantConfirmation.created_at.desc())
    )
    return ConfirmationListOut(items=[_out(tenant.db, row, job) for row in rows])


def start(tenant: TenantContext, job_id: uuid.UUID, candidate_id: uuid.UUID) -> ConfirmationOut:
    """Open the confirmation for a consultant, or return the one already open."""
    job = vendor_contacts.requirement(tenant, job_id)
    db = tenant.db
    if db.get(Candidate, candidate_id) is None:
        raise NotFoundError("Consultant not found.")
    row = _open_row(db, job.id, candidate_id)
    if row is None:
        row = ConsultantConfirmation(
            id=uuid.uuid4(),
            job_id=job.id,
            candidate_id=candidate_id,
            token=secrets.token_hex(16),
            created_by_user_id=tenant.user_id,
        )
        try:
            # A savepoint: when a concurrent request opened this confirmation first, the unique
            # (job, candidate) index refuses the insert and that request's row is returned.
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            row = _open_row(db, job.id, candidate_id)
            if row is None:
                raise
        else:
            log_activity(
                db,
                actor=tenant.actor,
                action="consultant_confirmation.created",
                entity_type="consultant_confirmation",
                entity_id=row.id,
                metadata={"job_id": str(job.id), "candidate_id": str(candidate_id)},
            )
            db.commit()
    return _out(db, row, job)


def _open_row(
    db: Session, job_id: uuid.UUID, candidate_id: uuid.UUID
) -> ConsultantConfirmation | None:
    return db.scalar(
        select(ConsultantConfirmation).where(
            ConsultantConfirmation.job_id == job_id,
            ConsultantConfirmation.candidate_id == candidate_id,
        )
    )


def update_answers(
    tenant: TenantContext, confirmation_id: uuid.UUID, data: AnswersIn
) -> ConfirmationOut:
    db = tenant.db
    row = _by_id(db, confirmation_id)
    job = db.get(JobOrder, row.job_id)
    changed = _apply(row, data)
    if changed:
        row.answered_at = _now()
        log_activity(
            db,
            actor=tenant.actor,
            action="consultant_confirmation.answered",
            entity_type="consultant_confirmation",
            entity_id=row.id,
            metadata={"job_id": str(row.job_id), "changed": changed},
        )
        db.commit()
    return _out(db, row, job)


def _apply(row: ConsultantConfirmation, data: AnswersIn) -> list[str]:
    """Set the points that were sent. Returns the keys whose value actually changed."""
    changed: list[str] = []
    for key in data.model_fields_set:
        if key == "notes":
            if data.notes != row.notes:
                row.notes = data.notes
                changed.append("notes")
            continue
        value = getattr(data, key)
        if getattr(row, key) != value:
            setattr(row, key, value)
            changed.append(key)
    return changed


def mark_sent(tenant: TenantContext, confirmation_id: uuid.UUID) -> ConfirmationOut:
    db = tenant.db
    row = _by_id(db, confirmation_id)
    job = db.get(JobOrder, row.job_id)
    row.sent_at = _now()
    log_activity(
        db,
        actor=tenant.actor,
        action="consultant_confirmation.sent",
        entity_type="consultant_confirmation",
        entity_id=row.id,
        metadata={"job_id": str(row.job_id), "candidate_id": str(row.candidate_id)},
    )
    db.commit()
    return _out(db, row, job)


# --- The consultant's link: no session, the token is the key ---

_TOKEN = re.compile(r"[0-9a-f]{32}")


def _ids(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    found = (
        cross_tenant_lookup("lookup_confirmation_link", token) if _TOKEN.fullmatch(token) else None
    )
    if found is None:
        raise NotFoundError("This link is not valid.")
    return found.agency_id, found.confirmation_id


def _public(db, row: ConsultantConfirmation, agency_id: uuid.UUID) -> PublicConfirmationOut:
    job = db.get(JobOrder, row.job_id)
    agency = db.get(Agency, agency_id)
    items = _items(row, job)
    return PublicConfirmationOut(
        agency_name=agency.name if agency else "Your recruiter",
        role_title=job.title or "Requirement",
        items=items,
        answered=sum(1 for item in items if item.answer is not None),
        total=len(items),
    )


def public_view(token: str) -> PublicConfirmationOut:
    agency_id, confirmation_id = _ids(token)
    with tenant_session(agency_id) as db:
        return _public(db, _by_id(db, confirmation_id), agency_id)


def public_answer(token: str, data: AnswersIn) -> PublicConfirmationOut:
    agency_id, confirmation_id = _ids(token)
    with tenant_session(agency_id) as db:
        row = _by_id(db, confirmation_id)
        changed = _apply(row, data)
        if changed:
            row.answered_at = _now()
            log_activity(
                db,
                actor=Actor.system(),
                action="consultant_confirmation.answered",
                entity_type="consultant_confirmation",
                entity_id=row.id,
                metadata={"job_id": str(row.job_id), "changed": changed, "via": "link"},
            )
            db.commit()
        return _public(db, row, agency_id)
