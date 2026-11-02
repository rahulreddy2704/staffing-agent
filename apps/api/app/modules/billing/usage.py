"""Usage metering: how many SMS segments and AI calls an agency used this billing period, and
whether its plan allows more.

Two small calls, each a few lines at the place where the thing happens:

    check(db, SMS_SEGMENTS, segments)   # before: False when the hard limit would be crossed
    record(db, SMS_SEGMENTS, segments)  # after: counts it; at 80% warns the owners, once

The SMS send site (outreach/delivery.py) has a session in hand. The LLM client (ai/llm.py) has
none, so `ai_call_allowed()` / `record_ai_call()` find the agency from the latest tenant query
of the calling thread (core/tenancy.py `current_agency_id`) and use their own short session.
They do nothing when no agency is known (scripts, evals).

A limit is checked before the call and counted after it, so concurrent calls can overshoot a
limit by what is in flight. The internal plan (no Stripe) is counted and never limited.
"""

import logging
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.alerts import security_alert
from app.core.db import run_after_commit
from app.core.tenancy import current_agency_id, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.billing import state as billing_state
from app.modules.billing.models import AI_CALLS, METRICS, SMS_SEGMENTS, UsageCounter

logger = logging.getLogger(__name__)

# Warn the owners when this fraction of a limit is used (4/5 kept in integers).
SOFT_NUMERATOR, SOFT_DENOMINATOR = 4, 5

_GSM_BASIC = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
_GSM_EXTENDED = frozenset("^{}\\[~]|€")  # each takes two of the 160 characters


def sms_segments(body: str) -> int:
    """How many segments carriers bill for `body`: 160 characters of GSM-7 (153 each once it
    is split), or 70 (67) when any character needs UCS-2, such as an emoji or a curly quote."""
    if all(char in _GSM_BASIC or char in _GSM_EXTENDED for char in body):
        length = sum(2 if char in _GSM_EXTENDED else 1 for char in body)
        single, multi = 160, 153
    else:
        length = len(body.encode("utf-16-le")) // 2  # an emoji is two UTF-16 units
        single, multi = 70, 67
    return 1 if length <= single else math.ceil(length / multi)


@dataclass(frozen=True, slots=True)
class Meter:
    metric: str
    used: int
    limit: int | None
    period_start: date

    @property
    def exhausted(self) -> bool:
        return self.limit is not None and self.used >= self.limit

    @property
    def warning(self) -> bool:
        """At or past 80% of the limit (and not simply unlimited)."""
        return (
            self.limit is not None and self.used * SOFT_DENOMINATOR >= self.limit * SOFT_NUMERATOR
        )


def _now() -> datetime:
    return datetime.now(UTC)


def _used(db: Session, metric: str, start: date) -> int:
    stmt = select(UsageCounter.used).where(
        UsageCounter.metric == metric, UsageCounter.period_start == start
    )
    return db.scalar(stmt) or 0


def meter(db: Session, metric: str, now: datetime | None = None) -> Meter:
    now = now or _now()
    state = billing_state.current(db, now)
    start = billing_state.period_start(state, now)
    return Meter(metric, _used(db, metric, start), state.limit(metric), start)


def meters(db: Session) -> list[Meter]:
    return [meter(db, metric) for metric in METRICS]


def check(db: Session, metric: str, amount: int = 1) -> bool:
    """Whether `amount` more fits in the plan's limit for this period."""
    current = meter(db, metric)
    return current.limit is None or current.used + amount <= current.limit


def record(db: Session, metric: str, amount: int = 1) -> Meter:
    """Count `amount` used, in the caller's transaction. The first time a period's use reaches
    80% of the limit, the owners get one email and an activity row is written."""
    now = _now()
    agency_id: uuid.UUID = db.info["agency_id"]
    state = billing_state.current(db, now)
    start = billing_state.period_start(state, now)
    table = UsageCounter.__table__
    row = db.execute(
        pg_insert(table)
        .values(
            id=uuid.uuid4(), agency_id=agency_id, metric=metric, period_start=start, used=amount
        )
        .on_conflict_do_update(
            constraint="uq_usage_counters_period",
            set_={"used": table.c.used + amount, "updated_at": func.now()},
        )
        .returning(table.c.id, table.c.used, table.c.soft_warned_at)
    ).one()
    result = Meter(metric, row.used, state.limit(metric), start)
    if result.warning and row.soft_warned_at is None:
        # Only the statement that sets the flag sends the email, even with concurrent callers.
        first = db.execute(
            update(table)
            .where(table.c.id == row.id, table.c.soft_warned_at.is_(None))
            .values(soft_warned_at=now)
            .returning(table.c.id)
        ).first()
        if first is not None:
            _warn_owners(db, agency_id, result, row.id)
    return result


def _warn_owners(db: Session, agency_id: uuid.UUID, meter_: Meter, counter_id: uuid.UUID) -> None:
    from app.modules.billing.tasks import send_usage_warning  # the task module imports Celery

    log_activity(
        db,
        actor=Actor.system(),
        action="billing.usage_warning",
        entity_type="usage_counter",
        entity_id=counter_id,
        metadata={"metric": meter_.metric, "used": meter_.used, "limit": meter_.limit},
    )
    args = (str(agency_id), meter_.metric, str(meter_.period_start))
    security_alert(
        f"usage:{agency_id}:{meter_.metric}:{meter_.period_start}",
        "An agency reached 80% of a usage limit",
        f"Agency {agency_id} has used {meter_.used} of {meter_.limit} {meter_.metric} this period. "
        "Spend and quota limits apply; check the billing page before the hard stop.",
    )
    run_after_commit(db, lambda: send_usage_warning.delay(*args))


# --- The LLM client has no session, so it asks by agency -----------------------------------


def ai_call_allowed(agency_id: uuid.UUID | None = None) -> bool:
    agency_id = agency_id or current_agency_id.get()
    if agency_id is None:
        return True
    with tenant_session(agency_id) as db:
        return check(db, AI_CALLS)


def record_ai_call(agency_id: uuid.UUID | None = None) -> None:
    """Count one Claude call. A failure here never fails the call that was made."""
    agency_id = agency_id or current_agency_id.get()
    if agency_id is None:
        return
    try:
        with tenant_session(agency_id) as db:
            record(db, AI_CALLS)
            db.commit()
    except Exception:
        logger.exception("could not record an AI call for metering")


__all__ = [
    "AI_CALLS",
    "SMS_SEGMENTS",
    "Meter",
    "check",
    "meter",
    "meters",
    "record",
    "sms_segments",
]
