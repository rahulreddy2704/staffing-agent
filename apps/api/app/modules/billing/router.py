"""Billing routes: overview, checkout, portal, seat changes, and webhook."""

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import AliasChoices, BaseModel, Field

from app.core.config import get_settings
from app.core.errors import DomainError
from app.core.tenancy import Tenant, TenantAdmin
from app.modules.billing import service
from app.modules.billing.webhook import handle_webhook

router = APIRouter(tags=["billing"])


class CheckoutIn(BaseModel):
    model_config = {"extra": "forbid"}
    plan: Literal["starter", "team", "agency"] = Field(
        default="starter", validation_alias=AliasChoices("plan", "plan_key")
    )
    seats: int = Field(default=1, ge=1, le=500)


class SeatsIn(BaseModel):
    model_config = {"extra": "forbid"}
    seats: int = Field(ge=1, le=500)


@router.get("/billing", tags=["billing"])
def get_overview(tenant: Tenant) -> dict:
    """Plan, seats, usage and buttons (owners only can change)."""
    return service.overview(tenant)


@router.post("/billing/checkout", tags=["billing"])
def create_checkout(body: CheckoutIn, tenant: TenantAdmin) -> dict:
    """Create a Stripe Checkout session. Only owners."""
    url = service.start_checkout(tenant, body.plan, body.seats)
    return {"checkout_url": url}


@router.post("/billing/portal", tags=["billing"])
def open_customer_portal(tenant: TenantAdmin) -> dict:
    """Open the Stripe Customer Portal. Only owners."""
    url = service.open_portal(tenant)
    return {"portal_url": url}


@router.post("/billing/seats", tags=["billing"])
def set_subscription_seats(body: SeatsIn, tenant: TenantAdmin) -> Response:
    """Change seat count. Only owners."""
    service.change_seats(tenant, body.seats)
    return Response(status_code=204)


@router.post("/billing/webhook", status_code=200, tags=["billing"])
async def webhook(request: Request) -> dict:
    """Stripe webhook: signature-checked, idempotent by event id."""
    settings = get_settings()
    if not settings.stripe_webhook_secret:
        raise DomainError("Webhook not configured.")

    body = await request.body()
    header = request.headers.get("Stripe-Signature")

    if not header:
        raise DomainError("Missing signature.")

    try:
        handle_webhook(body, header)
    except DomainError:
        raise
    except Exception as exc:
        raise DomainError(f"Webhook processing failed: {str(exc)}") from exc

    return {"status": "ok"}
