"""The submissions board (BS6): every submission by stage, follow-up reminders and the CSV.
No HTTP here.

Status moves go through service.set_status() (it stamps the milestones and logs from/to).
"No vendor reply in 48 hours" is a submission still "applied" whose last news, the time it
went out (or was last moved) or the recruiter's latest follow-up, is more than
FOLLOW_UP_AFTER ago.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import ColumnElement

from app.core.csv_export import to_csv
from app.core.errors import DomainError
from app.core.tenancy import TenantContext
from app.events.actor import Actor
from app.modules.candidates import normalize
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.submissions import service
from app.modules.submissions.models import Submission, SubmissionStatus

FOLLOW_UP_AFTER = timedelta(hours=48)
EXPORT_LIMIT = 10_000


def _now() -> datetime:
    return datetime.now(UTC)


def follow_up_due(now: datetime, after: timedelta = FOLLOW_UP_AFTER) -> ColumnElement[bool]:
    """SQL: still "applied" and nothing heard for `after` (C9's rule sets its own)."""
    last_news = func.greatest(
        Submission.status_changed_at,
        func.coalesce(Submission.followed_up_at, Submission.status_changed_at),
    )
    return and_(Submission.status == SubmissionStatus.APPLIED, last_news < now - after)


def is_follow_up_due(submission: Submission, now: datetime) -> bool:
    """follow_up_due() for one loaded submission."""
    last_news = submission.status_changed_at
    if submission.followed_up_at is not None and submission.followed_up_at > last_news:
        last_news = submission.followed_up_at
    return submission.status == SubmissionStatus.APPLIED and last_news < now - FOLLOW_UP_AFTER


@dataclass(frozen=True)
class BoardFilters:
    statuses: list[SubmissionStatus]
    # "me", a user id, or None: whoever applied it (or prepared it, before it went out).
    recruiter: str | None = None
    candidate_id: uuid.UUID | None = None
    vendor_id: uuid.UUID | None = None
    q: str | None = None
    follow_up: bool = False
    # A user who can't use Recruitment sees Bench Sales rows only, not client submittals.
    requirements_only: bool = False


def _filtered(tenant: TenantContext, filters: BoardFilters, now: datetime) -> Select:
    stmt = select(Submission)
    if filters.requirements_only:
        stmt = stmt.where(
            Submission.job_id.in_(
                select(JobOrder.id).where(JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT)
            )
        )
    if filters.recruiter:
        who = Submission.applied_by_user_id
        recruiter = tenant.user_id if filters.recruiter == "me" else _user_id(filters.recruiter)
        stmt = stmt.where(func.coalesce(who, Submission.created_by_user_id) == recruiter)
    if filters.candidate_id:
        stmt = stmt.where(Submission.candidate_id == filters.candidate_id)
    if filters.vendor_id:
        stmt = stmt.where(Submission.vendor_id == filters.vendor_id)
    text = normalize.clean_text(filters.q, 200)
    if text:
        stmt = (
            stmt.join(Candidate, Candidate.id == Submission.candidate_id)
            .join(JobOrder, JobOrder.id == Submission.job_id)
            .where(
                or_(
                    Candidate.full_name.icontains(text, autoescape=True),
                    JobOrder.title.icontains(text, autoescape=True),
                    Submission.end_client.icontains(text, autoescape=True),
                )
            )
        )
    if filters.follow_up:
        stmt = stmt.where(follow_up_due(now))
    return stmt


def _user_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise DomainError("recruiter must be a user id or 'me'.") from None


@dataclass
class Board:
    items: list[Submission]
    total: int
    # Per status, for the filters other than status (the column headers).
    counts: dict[str, int]
    follow_ups_due: int
    now: datetime


def board(tenant: TenantContext, filters: BoardFilters, *, limit: int, offset: int) -> Board:
    db, now = tenant.db, _now()
    base = _filtered(tenant, filters, now)
    counts = {status.value: 0 for status in SubmissionStatus}
    every = base.subquery()
    for status, count in db.execute(select(every.c.status, func.count()).group_by(every.c.status)):
        counts[SubmissionStatus(status).value] = count
    due = db.scalar(select(func.count()).select_from(base.where(follow_up_due(now)).subquery()))
    stmt = base.where(Submission.status.in_(filters.statuses)) if filters.statuses else base
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(
        stmt.options(*service.load_options(), selectinload(Submission.vendor))
        .order_by(Submission.status_changed_at.desc(), Submission.id)
        .limit(limit)
        .offset(offset)
    )
    return Board(list(items), total, counts, due or 0, now)


def mark_followed_up(db: Session, actor: Actor, submission: Submission, note: str | None) -> None:
    """The recruiter nudged the vendor or client: the reminder starts again from now. The
    caller commits (C9's follow-up list uses it too)."""
    if submission.status != SubmissionStatus.APPLIED:
        raise DomainError("Only a submission waiting on the vendor's reply can be followed up.")
    submission.followed_up_at = _now()
    service.log(db, actor, submission, "submission.followed_up", note=note)


def follow_up(tenant: TenantContext, submission_id: uuid.UUID, note: str | None) -> Submission:
    """The recruiter nudged the vendor: the 48-hour reminder starts again from now."""
    db = tenant.db
    submission = service._locked(db, submission_id)
    mark_followed_up(db, tenant.actor, submission, note)
    db.commit()
    return service.get(db, submission_id)


EXPORT_HEADER = (
    "Consultant", "Requirement", "End client", "Vendor", "Status", "Method", "Rate",
    "Applied at", "Applied by", "Vendor replied at", "Interview at", "Placed at",
    "Followed up at",
)  # fmt: skip


def export_csv(tenant: TenantContext, filters: BoardFilters) -> bytes:
    db, now = tenant.db, _now()
    stmt = _filtered(tenant, filters, now)
    if filters.statuses:
        stmt = stmt.where(Submission.status.in_(filters.statuses))
    rows = db.scalars(
        stmt.options(*service.load_options(), selectinload(Submission.vendor))
        .order_by(Submission.status_changed_at.desc(), Submission.id)
        .limit(EXPORT_LIMIT)
    )
    return to_csv(
        EXPORT_HEADER,
        (
            (
                s.candidate.full_name,
                s.job.title,
                s.end_client,
                s.vendor.company if s.vendor else None,
                s.status.value,
                s.method.value,
                f"{s.rate_submitted}/{s.rate_unit.value}" if s.rate_submitted else None,
                s.applied_at,
                s.applied_by.name if s.applied_by else None,
                s.vendor_responded_at,
                s.interviewed_at,
                s.placed_at,
                s.followed_up_at,
            )
            for s in rows
        ),
    )
