import uuid

from fastapi import APIRouter

from app.core.tenancy import Tenant
from app.modules.vendor_contacts import service
from app.modules.vendor_contacts.schemas import EmailedIn, RepliedIn, VendorContactOut

router = APIRouter(tags=["vendor-contacts"])


@router.get("/requirements/{job_id}/vendor-contact")
def get_vendor_contact(job_id: uuid.UUID, tenant: Tenant) -> VendorContactOut:
    return service.get(tenant, job_id)


@router.post("/requirements/{job_id}/vendor-contact/emailed")
def mark_emailed(job_id: uuid.UUID, data: EmailedIn, tenant: Tenant) -> VendorContactOut:
    return service.mark_emailed(tenant, job_id, data)


@router.post("/requirements/{job_id}/vendor-contact/replied")
def mark_replied(job_id: uuid.UUID, data: RepliedIn, tenant: Tenant) -> VendorContactOut:
    return service.mark_replied(tenant, job_id, data)


@router.post("/requirements/{job_id}/vendor-contact/confirm")
def confirm_open(job_id: uuid.UUID, tenant: Tenant) -> VendorContactOut:
    return service.confirm_open(tenant, job_id)
