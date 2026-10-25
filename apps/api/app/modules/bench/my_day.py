"""My day (mockup D): what a bench recruiter works through, replies first, then matches, then
follow-ups. Every number comes from records already on file, scoped to the signed-in recruiter.

"My consultants" are the candidates whose marketing owner is the recruiter. "Today" is the
UTC day, which is what the rest of the app uses for day boundaries.
"""

from datetime import UTC, datetime, time

from sqlalchemy import func, select

from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.bench.schemas import (
    MyDayOut,
    NewMatches,
    NewMatchItem,
    QuietVendorItem,
    QuietVendors,
    WaitingReplies,
    WaitingReplyItem,
)
from app.modules.candidates.models import Candidate
from app.modules.hotlists.models import HotlistItem, ItemStatus
from app.modules.jobs.models import JobOrder
from app.modules.outreach.models import OutreachThread
from app.modules.submissions.board import follow_up_due
from app.modules.submissions.models import Submission

DEFAULT_TARGET = 5
HIGH_SCORE = 75
SHOWN = 5


def target(agency: Agency | None) -> int:
    settings = agency.settings if agency and agency.settings else {}
    return int(settings.get("daily_submission_target", DEFAULT_TARGET))


def _new_matches(tenant: TenantContext) -> NewMatches:
    db = tenant.db
    open_items = (
        select(HotlistItem.id)
        .join(Candidate, Candidate.id == HotlistItem.candidate_id)
        .where(
            Candidate.marketing_owner_user_id == tenant.user_id,
            HotlistItem.status == ItemStatus.NEW,
            HotlistItem.rank.is_not(None),
        )
    )
    count = db.scalar(select(func.count()).select_from(open_items.subquery())) or 0
    high = (
        db.scalar(
            select(func.count())
            .select_from(HotlistItem)
            .where(HotlistItem.id.in_(open_items), HotlistItem.score >= HIGH_SCORE)
        )
        or 0
    )
    rows = db.execute(
        select(HotlistItem, Candidate.full_name, JobOrder.title)
        .join(Candidate, Candidate.id == HotlistItem.candidate_id)
        .join(JobOrder, JobOrder.id == HotlistItem.job_id)
        .where(HotlistItem.id.in_(open_items))
        .order_by(HotlistItem.score.desc(), HotlistItem.id)
        .limit(SHOWN)
    ).all()
    return NewMatches(
        count=count,
        high_score=high,
        items=[
            NewMatchItem(
                candidate_id=item.candidate_id,
                candidate_name=name,
                job_title=title,
                score=item.score,
            )
            for item, name, title in rows
        ],
    )


def _waiting_replies(tenant: TenantContext) -> WaitingReplies:
    db = tenant.db
    waiting = select(OutreachThread.id).where(
        OutreachThread.owner_user_id == tenant.user_id,
        OutreachThread.needs_reply.is_(True),
    )
    count = db.scalar(select(func.count()).select_from(waiting.subquery())) or 0
    oldest = db.scalar(
        select(func.min(OutreachThread.last_inbound_at)).where(OutreachThread.id.in_(waiting))
    )
    rows = db.execute(
        select(OutreachThread, Candidate.full_name)
        .join(Candidate, Candidate.id == OutreachThread.candidate_id)
        .where(OutreachThread.id.in_(waiting))
        .order_by(OutreachThread.last_inbound_at.asc().nulls_last())
        .limit(SHOWN)
    ).all()
    return WaitingReplies(
        count=count,
        oldest_at=oldest,
        items=[
            WaitingReplyItem(
                thread_id=thread.id,
                candidate_name=name,
                last_inbound_at=thread.last_inbound_at,
            )
            for thread, name in rows
        ],
    )


def _quiet_vendors(tenant: TenantContext) -> QuietVendors:
    db = tenant.db
    quiet = (
        select(Submission.id)
        .join(Candidate, Candidate.id == Submission.candidate_id)
        .where(
            Submission.applied_by_user_id == tenant.user_id,
            follow_up_due(datetime.now(UTC)),
        )
    )
    count = db.scalar(select(func.count()).select_from(quiet.subquery())) or 0
    rows = db.execute(
        select(Submission, Candidate.full_name)
        .join(Candidate, Candidate.id == Submission.candidate_id)
        .where(Submission.id.in_(quiet))
        .order_by(Submission.applied_at.asc().nulls_last())
        .limit(SHOWN)
    ).all()
    return QuietVendors(
        count=count,
        items=[
            QuietVendorItem(
                submission_id=submission.id,
                candidate_name=name,
                end_client=submission.end_client,
                applied_at=submission.applied_at,
            )
            for submission, name in rows
        ],
    )


def _submitted_today(tenant: TenantContext) -> int:
    start = datetime.combine(datetime.now(UTC).date(), time.min, tzinfo=UTC)
    return (
        tenant.db.scalar(
            select(func.count())
            .select_from(Submission)
            .where(
                Submission.applied_by_user_id == tenant.user_id,
                Submission.applied_at >= start,
            )
        )
        or 0
    )


def build(tenant: TenantContext) -> MyDayOut:
    agency = tenant.db.get(Agency, tenant.agency_id)
    return MyDayOut(
        target=target(agency),
        submitted_today=_submitted_today(tenant),
        new_matches=_new_matches(tenant),
        waiting_replies=_waiting_replies(tenant),
        quiet_vendors=_quiet_vendors(tenant),
    )


def set_target(tenant: TenantContext, value: int) -> MyDayOut:
    """The agency's daily submission target. Admins set it; it's logged like other settings."""
    db = tenant.db
    agency = db.get(Agency, tenant.agency_id)
    if target(agency) != value:
        agency.settings = (agency.settings or {}) | {"daily_submission_target": value}
        log_activity(
            db,
            actor=tenant.actor,
            action="bench.daily_target_updated",
            entity_type="agency",
            entity_id=agency.id,
            metadata={"target": value},
        )
        db.commit()
    return build(tenant)
