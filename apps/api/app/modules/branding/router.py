"""Branding router: logo upload, settings management."""

from fastapi import APIRouter, UploadFile
from pydantic import BaseModel, Field

from app.core.tenancy import TenantAdmin
from app.modules.auth.schemas import AgencyOut
from app.modules.branding import service

router = APIRouter(tags=["branding"])

# The service caps logos at 5 MB; the rest is multipart framing.
MAX_LOGO_REQUEST_BYTES = 6 * 1024 * 1024


class BrandingIn(BaseModel):
    brand_name: str | None = Field(None, max_length=100)
    accent_color: str | None = Field(None, pattern=r"^#[0-9a-f]{6}$")
    resume_template: str | None = Field(None, pattern="^(classic|compact)$")


@router.get("/agency/branding", status_code=200)
def get_branding(tenant: TenantAdmin) -> dict:
    return service.get_branding(tenant)


@router.patch("/agency/branding", status_code=200)
def update_branding(data: BrandingIn, tenant: TenantAdmin) -> AgencyOut:
    """Update agency branding: brand name, accent color, resume template."""
    agency = service.update_branding(
        tenant,
        brand_name=data.brand_name,
        accent_color=data.accent_color,
        resume_template=data.resume_template,
    )
    return AgencyOut.model_validate(agency)


@router.post("/agency/branding/logo", status_code=200)
def upload_logo(file: UploadFile, tenant: TenantAdmin) -> dict:
    """Upload agency logo."""
    logo_key = service.upload_logo(tenant, file.file.read(), file.content_type or "")
    service.update_branding(tenant, logo_key=logo_key)
    return {"logo_key": logo_key}
