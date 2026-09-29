"""The requirements feed: filters, then one entry per role. No HTTP here.

Filters apply to each posting; matching postings are then grouped by dedupe_group_id, so a
role one vendor posts as C2C and another as W2 only shows under "C2C only" with just the C2C
posting. Newest roles first.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Select, any_, case, func, literal, or_, select
from sqlalchemy.orm import selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.tenancy import TenantContext
from app.modules.candidates import normalize
from app.modules.jobs.models import JobKind, JobOrder, RemoteType
from app.modules.requirements.service import group_key, is_open, now, seen_at

HOURS_PER_YEAR = Decimal(2080)


@dataclass
class FeedFilters:
    q: str | None = None
    # "only": C2C accepted; "include_unknown": also postings that don't say; "all".
    c2c: Literal["only", "include_unknown", "all"] = "only"
    skills: list[str] = field(default_factory=list)
    visa: str | None = None  # a WorkAuthorization the requirement must accept
    rate_min: Decimal | None = None  # per hour
    location: str | None = None  # a city or state
    remote: list[RemoteType] = field(default_factory=list)
    posted_within_days: int | None = None
    vendor_id: uuid.UUID | None = None
    source_id: uuid.UUID | None = None  # the BS1 source it came from
    include_expired: bool = False
    limit: int = 25
    offset: int = 0


@dataclass(frozen=True, slots=True)
class RequirementGroup:
    group_id: uuid.UUID
    items: list[JobOrder]  # matching members, newest first


def _hourly_rate() -> ColumnElement[Any]:
    """The posting's one rate (C2 may read it as bill or pay), per hour."""
    rate = func.coalesce(JobOrder.bill_rate, JobOrder.pay_rate_max)
    return case((JobOrder.rate_unit == "year", rate / HOURS_PER_YEAR), else_=rate)


def _filtered(filters: FeedFilters) -> Select[tuple[JobOrder]]:
    stmt = select(JobOrder).where(JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT)
    if not filters.include_expired:
        stmt = stmt.where(is_open())
    if filters.c2c == "only":
        stmt = stmt.where(JobOrder.c2c_allowed.is_(True))
    elif filters.c2c == "include_unknown":
        stmt = stmt.where(JobOrder.c2c_allowed.is_not(False))
    q = normalize.clean_text(filters.q, 200)
    if q:
        stmt = stmt.where(
            or_(
                JobOrder.search_vector.op("@@")(func.websearch_to_tsquery("english", q)),
                JobOrder.search_vector.op("@@")(func.websearch_to_tsquery("simple", q)),
                JobOrder.end_client.icontains(q, autoescape=True),
            )
        )
    for skill in normalize.normalize_skills(list(filters.skills)):
        # Every skill asked for is a must-have or nice-to-have (any spelling case).
        listed = (
            func.unnest(func.array_cat(JobOrder.must_have_skills, JobOrder.nice_to_have_skills))
            .table_valued("value")
            .render_derived()
        )
        named = select(1).select_from(listed).where(func.lower(listed.c.value) == skill.lower())
        stmt = stmt.where(named.exists())
    if filters.visa:
        # Accepts it: no allowed list, or on the list; and not refused.
        visa = literal(filters.visa)
        stmt = stmt.where(
            or_(JobOrder.work_auth_allowed == [], visa == any_(JobOrder.work_auth_allowed)),
            ~(visa == any_(JobOrder.work_auth_blocked)),
        )
    if filters.rate_min is not None:
        stmt = stmt.where(_hourly_rate() >= filters.rate_min)
    location = normalize.clean_text(filters.location, 100)
    if location:
        state = normalize.normalize_state(location)
        stmt = stmt.where(or_(JobOrder.state == state, JobOrder.city.icontains(location)))
    if filters.remote:
        stmt = stmt.where(JobOrder.remote_type.in_(filters.remote))
    if filters.posted_within_days:
        since = now() - timedelta(days=filters.posted_within_days)
        stmt = stmt.where(seen_at() >= since)
    if filters.vendor_id:
        stmt = stmt.where(JobOrder.vendor_id == filters.vendor_id)
    if filters.source_id:
        stmt = stmt.where(JobOrder.source_id == filters.source_id)
    return stmt


def feed(tenant: TenantContext, filters: FeedFilters) -> tuple[list[RequirementGroup], int]:
    """Matching requirements, one entry per role, and how many roles match."""
    matching = _filtered(filters).with_only_columns(
        JobOrder.id, group_key().label("group_id"), seen_at().label("seen_at")
    )
    members = matching.subquery()
    groups = select(members.c.group_id, func.max(members.c.seen_at).label("latest")).group_by(
        members.c.group_id
    )
    total = tenant.db.scalar(select(func.count()).select_from(groups.subquery())) or 0
    page = tenant.db.execute(
        groups.order_by(func.max(members.c.seen_at).desc(), members.c.group_id)
        .limit(filters.limit)
        .offset(filters.offset)
    ).all()
    group_ids = [row.group_id for row in page]
    if not group_ids:
        return [], total
    rows = tenant.db.scalars(
        select(JobOrder)
        .where(JobOrder.id.in_(select(members.c.id).where(members.c.group_id.in_(group_ids))))
        .options(selectinload(JobOrder.vendor), selectinload(JobOrder.origin))
        .order_by(seen_at().desc(), JobOrder.id)
    )
    by_group: dict[uuid.UUID, list[JobOrder]] = {group_id: [] for group_id in group_ids}
    for job in rows:
        by_group[job.dedupe_group_id or job.id].append(job)
    return [RequirementGroup(group_id, by_group[group_id]) for group_id in group_ids], total
