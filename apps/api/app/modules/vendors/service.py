"""Vendors: the staffing companies that post requirements. No HTTP here.

Requirements find their vendor by email domain first (a domain names one company; free-mail
domains are never stored), then by normalized company name. A vendor seen for the first time
is created with what the posting shows; a recruiter can correct it.
"""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates.normalize import company_key
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.vendors.models import Vendor
from app.modules.vendors.schemas import VendorUpdateIn

MAX_CONTACTS = 20


def vendor_key(company: str) -> str:
    return company_key(company) or company.strip().lower()[:200]


def _add_contact(vendor: Vendor, name: str | None, email: str | None) -> bool:
    if not email or any(c.get("email") == email for c in vendor.contacts):
        return False
    if len(vendor.contacts) >= MAX_CONTACTS:
        return False
    vendor.contacts = [*vendor.contacts, {"name": name, "email": email}]
    return True


def find_or_create(
    db: Session,
    *,
    actor: Actor,
    company: str | None,
    domain: str | None,
    contact_name: str | None = None,
    contact_email: str | None = None,
) -> Vendor | None:
    """The posting's vendor, created on first sight. None when the posting names none.

    Callers serialize per agency (requirements take an advisory lock), so two postings from
    one new vendor don't race to create it.
    """
    vendor = db.scalar(select(Vendor).where(Vendor.domain == domain)) if domain else None
    if vendor is None and company:
        vendor = db.scalar(select(Vendor).where(Vendor.company_key == vendor_key(company)))
        if vendor is not None and vendor.domain is None and domain:
            vendor.domain = domain
    if vendor is not None:
        _add_contact(vendor, contact_name, contact_email)
        return vendor
    if not company:
        return None
    vendor = Vendor(
        id=uuid.uuid4(),
        company=company[:200],
        company_key=vendor_key(company),
        domain=domain,
        contacts=[],
    )
    _add_contact(vendor, contact_name, contact_email)
    db.add(vendor)
    log_activity(
        db,
        actor=actor,
        action="vendor.created",
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={"company": vendor.company, "domain": domain},
    )
    return vendor


def list_vendors(
    tenant: TenantContext, q: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[list[tuple[Vendor, int]], int]:
    """Vendors with how many requirements each has posted, most active first."""
    counts = (
        select(JobOrder.vendor_id, func.count().label("n"))
        .where(JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT, JobOrder.vendor_id.is_not(None))
        .group_by(JobOrder.vendor_id)
        .subquery()
    )
    stmt = select(Vendor, func.coalesce(counts.c.n, 0)).outerjoin(
        counts, counts.c.vendor_id == Vendor.id
    )
    if q and q.strip():
        term = q.strip()
        stmt = stmt.where(
            Vendor.company.icontains(term, autoescape=True)
            | Vendor.domain.icontains(term, autoescape=True)
        )
    total = tenant.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = tenant.db.execute(
        stmt.order_by(func.coalesce(counts.c.n, 0).desc(), Vendor.company, Vendor.id)
        .limit(limit)
        .offset(offset)
    )
    return [(vendor, count) for vendor, count in rows], total


def get_vendor(tenant: TenantContext, vendor_id: uuid.UUID) -> Vendor:
    vendor = tenant.db.get(Vendor, vendor_id)
    if vendor is None:
        raise NotFoundError("Vendor not found.")
    return vendor


def requirement_count(tenant: TenantContext, vendor_id: uuid.UUID) -> int:
    return (
        tenant.db.scalar(
            select(func.count()).where(
                JobOrder.vendor_id == vendor_id, JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT
            )
        )
        or 0
    )


def update_vendor(tenant: TenantContext, vendor_id: uuid.UUID, data: VendorUpdateIn) -> Vendor:
    vendor = get_vendor(tenant, vendor_id)
    changes: dict[str, Any] = {}
    for name in data.model_fields_set:
        value = getattr(data, name)
        if name == "contacts":
            value = [contact.model_dump() for contact in value or []]
        if name == "notes":
            value = value or None
        if name == "company" and value is None:
            continue
        if getattr(vendor, name) != value:
            changes[name] = value
    if not changes:
        return vendor
    if "company" in changes:
        vendor.company_key = vendor_key(changes["company"])
    for name, value in changes.items():
        setattr(vendor, name, value)
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="vendor.updated",
        entity_type="vendor",
        entity_id=vendor.id,
        metadata={"fields": sorted(changes)},
    )
    try:
        tenant.db.commit()
    except IntegrityError as exc:
        tenant.db.rollback()
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint == "uq_vendors_agency_company_key":
            raise ConflictError("Another vendor already has that name.") from None
        if constraint == "uq_vendors_agency_domain":
            raise ConflictError("Another vendor already has that email domain.") from None
        raise
    return vendor
