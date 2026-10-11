"""The plans an agency can buy. Each is one recurring Stripe Price charged per seat (quantity =
seats), and includes SMS segments and AI calls per seat per billing month.

The quotas live here; the price ids come from the environment (STRIPE_PRICE_STARTER, _TEAM,
_AGENCY), and Stripe holds the amounts. To change a plan's allowance, change it here.
"""

from dataclasses import dataclass

from app.core.config import Settings, get_settings


@dataclass(frozen=True, slots=True)
class Plan:
    key: str
    label: str
    summary: str
    # Allowance per seat and month: SMS segments (a long text is several) and Claude calls.
    sms_per_seat: int
    ai_per_seat: int


PLANS: tuple[Plan, ...] = (
    Plan("starter", "Starter", "For a small desk getting going.", 300, 1_000),
    Plan("team", "Team", "For a growing team that texts candidates every day.", 1_000, 3_000),
    Plan("agency", "Agency", "For a busy agency running several desks.", 3_000, 10_000),
)


def plan_by_key(key: str | None) -> Plan | None:
    return next((plan for plan in PLANS if plan.key == key), None)


def price_id(plan: Plan, settings: Settings | None = None) -> str | None:
    """The Stripe Price for `plan`, or None when it isn't configured (the plan isn't offered)."""
    settings = settings or get_settings()
    return getattr(settings, f"stripe_price_{plan.key}", None) or None


def plan_for_price(price: str | None, settings: Settings | None = None) -> Plan | None:
    if not price:
        return None
    return next((plan for plan in PLANS if price_id(plan, settings) == price), None)


def available(settings: Settings | None = None) -> list[Plan]:
    return [plan for plan in PLANS if price_id(plan, settings)]
