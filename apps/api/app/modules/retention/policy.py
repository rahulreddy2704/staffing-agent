"""Per-agency retention settings, stored in agencies.settings["retention"].

Status: the defaults and the minimum below are PENDING LEGAL REVIEW. Change them in code only
after that review. An agency may set any value between the minimum and the maximum.

Deletion requests are not queued: DELETE on a candidate runs when it's made, far inside the
30-day commitment. A deletion the law keeps the record of (a candidate submitted to a client)
is refused rather than deferred, and how to handle that case is part of the legal review.
"""

from dataclasses import dataclass
from typing import Any

from app.core.errors import DomainError

STATUS = "pending legal review"
DEFAULT_ANONYMISE_AFTER_MONTHS = 24
MIN_ANONYMISE_AFTER_MONTHS = 12
MAX_ANONYMISE_AFTER_MONTHS = 120
DELETION_SLA_DAYS = 30


@dataclass(frozen=True)
class RetentionPolicy:
    anonymise_after_months: int
    status: str = STATUS


def validate(months: int) -> int:
    if not MIN_ANONYMISE_AFTER_MONTHS <= months <= MAX_ANONYMISE_AFTER_MONTHS:
        raise DomainError(
            f"Retention must be between {MIN_ANONYMISE_AFTER_MONTHS} and "
            f"{MAX_ANONYMISE_AFTER_MONTHS} months."
        )
    return months


def policy_for(agency_settings: dict[str, Any] | None) -> RetentionPolicy:
    stored = (agency_settings or {}).get("retention", {})
    months = stored.get("anonymise_after_months", DEFAULT_ANONYMISE_AFTER_MONTHS)
    if not isinstance(months, int) or not (
        MIN_ANONYMISE_AFTER_MONTHS <= months <= MAX_ANONYMISE_AFTER_MONTHS
    ):
        months = DEFAULT_ANONYMISE_AFTER_MONTHS
    return RetentionPolicy(anonymise_after_months=months)
