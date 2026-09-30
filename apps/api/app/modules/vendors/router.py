import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant
from app.modules.vendors import service
from app.modules.vendors.schemas import VendorListOut, VendorOut, VendorUpdateIn

router = APIRouter(tags=["vendors"])


@router.get("/vendors")
def list_vendors(
    tenant: Tenant,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
) -> VendorListOut:
    rows, total = service.list_vendors(tenant, q, limit, offset)
    items = [
        VendorOut.model_validate(vendor).model_copy(update={"requirement_count": count})
        for vendor, count in rows
    ]
    return VendorListOut(items=items, total=total)


@router.get("/vendors/{vendor_id}")
def get_vendor(vendor_id: uuid.UUID, tenant: Tenant) -> VendorOut:
    vendor = service.get_vendor(tenant, vendor_id)
    count = service.requirement_count(tenant, vendor.id)
    return VendorOut.model_validate(vendor).model_copy(update={"requirement_count": count})


@router.patch("/vendors/{vendor_id}")
def update_vendor(vendor_id: uuid.UUID, data: VendorUpdateIn, tenant: Tenant) -> VendorOut:
    vendor = service.update_vendor(tenant, vendor_id, data)
    count = service.requirement_count(tenant, vendor.id)
    return VendorOut.model_validate(vendor).model_copy(update={"requirement_count": count})
