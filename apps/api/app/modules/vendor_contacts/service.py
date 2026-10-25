"""The vendor step before Apply: email the vendor, record the reply, confirm the role is open.

Nothing is sent by the app. The recruiter copies the message into their own mailbox, sends it,
then clicks "Sent", so the vendor only ever hears from a person (rule 15's spirit). The state
only moves forward: not contacted, emailed, replied, confirmed open.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.jobs.models import JobKind, JobOrder, RemoteType
from app.modules.vendor_contacts.models import VendorContact, VendorContactStatus
from app.modules.vendor_contacts.schemas import EmailedIn, RepliedIn, Template, VendorContactOut


def _now() -> datetime:
    return datetime.now(UTC)


def requirement(tenant: TenantContext, job_id: uuid.UUID) -> JobOrder:
    job = tenant.db.get(JobOrder, job_id)
    if job is None or job.kind != JobKind.EXTERNAL_REQUIREMENT:
        raise NotFoundError("Requirement not found.")
    return job


def _row(db: Session, job_id: uuid.UUID, *, lock: bool = False) -> VendorContact | None:
    stmt = select(VendorContact).where(VendorContact.job_id == job_id)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def apply_unlocked(db: Session, job: JobOrder) -> bool:
    """Apply stays locked on a vendor requirement until the vendor confirms the role is open."""
    if job.kind != JobKind.EXTERNAL_REQUIREMENT:
        return True
    status = db.scalar(select(VendorContact.status).where(VendorContact.job_id == job.id))
    return status == VendorContactStatus.CONFIRMED_OPEN


def template(job: JobOrder) -> Template:
    """The message to copy. Only what's on file goes in; a missing value is left out."""
    first = (job.vendor_contact_name or "").split()[0] if job.vendor_contact_name else None
    title = job.title or "requirement"
    place = ""
    if job.city:
        place = f" in {job.city}"
        if job.remote_type == RemoteType.HYBRID:
            place += " (hybrid)"
    client = f" for {job.end_client}" if job.end_client else ""
    work = f", the work type ({job.remote_type.value})" if job.remote_type else ""
    greeting = f"Hi {first}," if first else "Hi,"
    body = (
        f"{greeting} I'm following up on the {title} C2C role{place}{client}. Is it still open? "
        f"Please confirm the C2C rate{work}, and whether the client accepts all visa types."
    )
    return Template(subject=f"{title}: is it still open?", body=body)


def view(db: Session, job: JobOrder) -> VendorContactOut:
    row = _row(db, job.id)
    return VendorContactOut(
        job_id=job.id,
        status=row.status if row else VendorContactStatus.NOT_CONTACTED,
        vendor_name=job.vendor_contact_name,
        vendor_email=job.vendor_contact_email,
        template=template(job),
        sent_subject=row.sent_subject if row else None,
        sent_body=row.sent_body if row else None,
        emailed_at=row.emailed_at if row else None,
        reply_note=row.reply_note if row else None,
        replied_at=row.replied_at if row else None,
        confirmed_at=row.confirmed_at if row else None,
        apply_unlocked=apply_unlocked(db, job),
    )


def get(tenant: TenantContext, job_id: uuid.UUID) -> VendorContactOut:
    return view(tenant.db, requirement(tenant, job_id))


def _locked(tenant: TenantContext, job: JobOrder) -> VendorContact:
    row = _row(tenant.db, job.id, lock=True)
    if row is None:
        row = VendorContact(
            id=uuid.uuid4(), job_id=job.id, status=VendorContactStatus.NOT_CONTACTED
        )
        tenant.db.add(row)
    return row


def _log(tenant: TenantContext, row: VendorContact, action: str, job: JobOrder) -> None:
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action=action,
        entity_type="vendor_contact",
        entity_id=row.id,
        metadata={"job_id": str(job.id), "status": row.status},
    )


def mark_emailed(tenant: TenantContext, job_id: uuid.UUID, data: EmailedIn) -> VendorContactOut:
    job = requirement(tenant, job_id)
    if not job.vendor_contact_email:
        raise DomainError("This requirement has no vendor email on file.")
    row = _locked(tenant, job)
    if row.status not in (VendorContactStatus.NOT_CONTACTED, VendorContactStatus.EMAILED):
        raise ConflictError("The vendor has already replied. Record the reply instead.")
    row.status = VendorContactStatus.EMAILED
    row.sent_subject, row.sent_body = data.subject, data.body
    row.emailed_at = _now()
    _log(tenant, row, "vendor_contact.emailed", job)
    tenant.db.commit()
    return view(tenant.db, job)


def mark_replied(tenant: TenantContext, job_id: uuid.UUID, data: RepliedIn) -> VendorContactOut:
    job = requirement(tenant, job_id)
    row = _locked(tenant, job)
    if row.status != VendorContactStatus.EMAILED:
        raise ConflictError("Mark the message as sent before recording a reply.")
    row.status = VendorContactStatus.REPLIED
    row.reply_note = data.note
    row.replied_at = _now()
    _log(tenant, row, "vendor_contact.replied", job)
    tenant.db.commit()
    return view(tenant.db, job)


def confirm_open(tenant: TenantContext, job_id: uuid.UUID) -> VendorContactOut:
    job = requirement(tenant, job_id)
    row = _locked(tenant, job)
    if row.status != VendorContactStatus.REPLIED:
        raise ConflictError("Record the vendor's reply before confirming the role.")
    row.status = VendorContactStatus.CONFIRMED_OPEN
    row.confirmed_at = _now()
    row.confirmed_by_user_id = tenant.user_id
    _log(tenant, row, "vendor_contact.confirmed", job)
    tenant.db.commit()
    return view(tenant.db, job)
