"""Onboarding router: checklist and progress tracking."""

from fastapi import APIRouter

from app.core.tenancy import Tenant
from app.modules.onboarding import service

router = APIRouter(tags=["onboarding"])


@router.get("/onboarding", status_code=200)
def get_onboarding_progress(tenant: Tenant) -> dict:
    """Get onboarding checklist and progress."""
    return service.get_onboarding_progress(tenant)
