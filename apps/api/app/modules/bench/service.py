"""The bench: consultants the agency markets to C2C requirements (BS0). No HTTP here.

Bench fields live on `candidates`; membership rules are in membership.py. This module lists
the bench (filters, counts per status, days on bench) and applies bulk actions.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Literal

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import selectinload

from app.core.errors import DomainError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.bench import membership
from app.modules.bench.schemas import BenchActionIn
from app.modules.candidates import normalize
from app.modules.candidates import service as candidates
from app.modules.candidates.models import BenchStatus, Candidate, TaxTerm, WorkAuthorization

Sort = Literal["days", "name", "updated"]


@dataclass
class BenchFilters:
    q: str | None = None
    status: list[BenchStatus] = field(default_factory=list)
    visa: list[WorkAuthorization] = field(default_factory=list)
    owner: str | None = None  # a user id, "me" or "unassigned"
    tax_term: TaxTerm | None = None
    remote_only: bool | None = None
    min_days: int | None = None
    sort: Sort = "days"
    limit: int = 50
    offset: int = 0


@dataclass
class BenchList:
    items: list[Candidate]
    total: int
    counts: dict[str, int]


def _filtered(filters: BenchFilters, user_id: uuid.UUID, *, with_status: bool) -> Select[Any]:
    stmt = select(Candidate).where(Candidate.is_bench.is_(True))
    q = normalize.clean_text(filters.q, 200)
    if q:
        stmt = stmt.where(candidates.keyword_condition(q))
    if with_status and filters.status:
        stmt = stmt.where(Candidate.bench_status.in_(filters.status))
    if filters.visa:
        stmt = stmt.where(Candidate.work_authorization.in_(filters.visa))
    if filters.owner == "me":
        stmt = stmt.where(Candidate.marketing_owner_user_id == user_id)
    elif filters.owner == "unassigned":
        stmt = stmt.where(Candidate.marketing_owner_user_id.is_(None))
    elif filters.owner:
        try:
            stmt = stmt.where(Candidate.marketing_owner_user_id == uuid.UUID(filters.owner))
        except ValueError:
            raise DomainError("owner must be a user id, 'me' or 'unassigned'.") from None
    if filters.tax_term is not None:
        stmt = stmt.where(Candidate.tax_terms_ok.contains([filters.tax_term.value]))
    if filters.remote_only is not None:
        stmt = stmt.where(Candidate.remote_only.is_(filters.remote_only))
    if filters.min_days:
        # On the bench at least min_days (placed consultants have no days on bench).
        stmt = stmt.where(
            Candidate.bench_status != BenchStatus.PLACED,
            Candidate.bench_since <= membership.today() - timedelta(days=filters.min_days),
        )
    return stmt


def list_bench(tenant: TenantContext, filters: BenchFilters) -> BenchList:
    db = tenant.db
    counts = {status.value: 0 for status in BenchStatus}
    everyone = _filtered(filters, tenant.user_id, with_status=False).subquery()
    for status, count in db.execute(
        select(everyone.c.bench_status, func.count()).group_by(everyone.c.bench_status)
    ):
        counts[status] = count
    stmt = _filtered(filters, tenant.user_id, with_status=True)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if filters.sort == "name":
        stmt = stmt.order_by(Candidate.name_key, Candidate.id)
    elif filters.sort == "updated":
        stmt = stmt.order_by(Candidate.updated_at.desc(), Candidate.id)
    else:  # longest on the bench first; placed consultants last
        placed_last = case((Candidate.bench_status == BenchStatus.PLACED, 1), else_=0)
        stmt = stmt.order_by(placed_last, Candidate.bench_since, Candidate.name_key, Candidate.id)
    items = db.scalars(
        stmt.options(selectinload(Candidate.marketing_owner))
        .limit(filters.limit)
        .offset(filters.offset)
    )
    return BenchList(list(items), total, counts)


@dataclass
class ActionResult:
    updated: int = 0
    unchanged: int = 0
    not_found: int = 0


def apply_action(tenant: TenantContext, data: BenchActionIn) -> ActionResult:
    """One action for up to 200 consultants, one activity per consultant changed."""
    db = tenant.db
    ids = sorted(set(data.candidate_ids))
    rows = list(
        db.scalars(
            select(Candidate).where(Candidate.id.in_(ids)).order_by(Candidate.id).with_for_update()
        )
    )
    result = ActionResult(not_found=len(ids) - len(rows))
    if data.action == "assign_owner":
        membership.check_owner(db, data.marketing_owner_user_id)
    for candidate in rows:
        if _apply_one(tenant, candidate, data):
            result.updated += 1
        else:
            result.unchanged += 1
    if result.updated:
        db.commit()
    return result


def _apply_one(tenant: TenantContext, candidate: Candidate, data: BenchActionIn) -> bool:
    actor = tenant.actor
    if data.action == "add":
        return membership.set_membership(
            tenant.db, actor, candidate, is_bench=True, status=data.bench_status
        )
    if data.action == "remove":
        return membership.set_membership(tenant.db, actor, candidate, is_bench=False, status=None)
    if not candidate.is_bench:
        return False  # status and owner changes are for consultants on the bench
    if data.action == "set_status":
        return membership.set_membership(
            tenant.db, actor, candidate, is_bench=None, status=data.bench_status
        )
    if candidate.marketing_owner_user_id == data.marketing_owner_user_id:
        return False
    candidate.marketing_owner_user_id = data.marketing_owner_user_id
    log_activity(
        tenant.db,
        actor=actor,
        action="candidate.updated",
        entity_type="candidate",
        entity_id=candidate.id,
        metadata={"fields": ["marketing_owner_user_id"], "via": "bench"},
    )
    return True
