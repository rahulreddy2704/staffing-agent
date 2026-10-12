"""Owners and admins read and set the agency's retention period."""

from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.tenancy import TenantAdmin
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.retention import policy
from app.modules.retention.policy import RetentionPolicy

router = APIRouter(tags=["retention"], prefix="/agency/retention")


class RetentionOut(BaseModel):
    anonymise_after_months: int
    minimum_months: int = policy.MIN_ANONYMISE_AFTER_MONTHS
    maximum_months: int = policy.MAX_ANONYMISE_AFTER_MONTHS
    status: str = policy.STATUS


class RetentionIn(BaseModel):
    anonymise_after_months: Annotated[int, Field(strict=True)]


def _out(p: RetentionPolicy) -> RetentionOut:
    return RetentionOut(anonymise_after_months=p.anonymise_after_months)


@router.get("", response_model=RetentionOut)
def get_retention(tenant: TenantAdmin) -> RetentionOut:
    agency = tenant.db.get(Agency, tenant.agency_id)
    return _out(policy.policy_for(agency.settings if agency else None))


@router.put("", response_model=RetentionOut)
def set_retention(data: RetentionIn, tenant: TenantAdmin) -> RetentionOut:
    months = policy.validate(data.anonymise_after_months)
    agency = tenant.db.get(Agency, tenant.agency_id)
    agency.settings = (agency.settings or {}) | {"retention": {"anonymise_after_months": months}}
    log_activity(
        tenant.db,
        actor=tenant.actor,
        action="agency.retention_updated",
        entity_type="agency",
        entity_id=agency.id,
        metadata={"anonymise_after_months": months},
    )
    tenant.db.commit()
    return _out(RetentionPolicy(anonymise_after_months=months))
