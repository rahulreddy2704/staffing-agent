"""Branding service: logo upload, retrieval, export integration."""

import logging
import uuid
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequestError
from app.core.storage import get_storage
from app.core.tenancy import TenantContext
from app.modules.auth.models import Agency
from app.events.activity import log_activity

logger = logging.getLogger(__name__)


def upload_logo(tenant: TenantContext, image_bytes: bytes) -> str:
    """Upload a logo. Returns storage key."""
    if not image_bytes:
        raise BadRequestError("Logo file is empty.")
    if len(image_bytes) > 5 * 1024 * 1024:  # 5 MB limit
        raise BadRequestError("Logo file is too large.")

    # Store with auth-required serving
    storage = get_storage()
    key = f"branding/logo-{tenant.agency_id}-{uuid.uuid4().hex[:8]}"
    storage.save(key, image_bytes)
    return key


def get_logo_url(tenant: TenantContext, logo_key: Optional[str]) -> Optional[str]:
    """Get authenticated URL for logo (if stored, otherwise None)."""
    if not logo_key:
        return None
    storage = get_storage()
    return storage.get_signed_url(logo_key)


def update_branding(
    tenant: TenantContext,
    brand_name: Optional[str] = None,
    accent_color: Optional[str] = None,
    resume_template: Optional[str] = None,
    logo_key: Optional[str] = None,
) -> Agency:
    """Update agency branding settings."""
    db = tenant.db
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    if agency is None:
        raise ValueError("Agency not found")

    branding = dict(agency.settings.get("branding", {}) if agency.settings else {})
    changed = False

    if brand_name is not None and branding.get("brand_name") != brand_name:
        branding["brand_name"] = brand_name
        changed = True

    if accent_color is not None and branding.get("accent_color") != accent_color:
        branding["accent_color"] = accent_color
        changed = True

    if resume_template is not None and branding.get("resume_template") != resume_template:
        if resume_template not in ("classic", "compact"):
            raise BadRequestError("Template must be 'classic' or 'compact'.")
        branding["resume_template"] = resume_template
        changed = True

    if logo_key is not None and branding.get("logo_key") != logo_key:
        branding["logo_key"] = logo_key
        changed = True

    if changed:
        agency.settings = (agency.settings or {}) | {"branding": branding}
        log_activity(
            db,
            actor=tenant.actor,
            action="branding.updated",
            entity_type="agency",
            entity_id=agency.id,
            metadata={k: v for k, v in branding.items() if k != "logo_key"},
        )
        db.commit()

    return agency


def get_branding(agency_id: uuid.UUID) -> dict:
    """Get branding settings for an agency (for exports)."""
    from app.core.db import get_session

    with get_session(agency_id) as db:
        agency = db.get(Agency, agency_id)
        if agency is None:
            return {}
        return agency.settings.get("branding", {}) if agency.settings else {}
