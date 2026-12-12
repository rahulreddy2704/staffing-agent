"""The recruiter's side: offers and interviews as the UI lists them, and the actions on them.
No HTTP here. Rules live in offers.py, lifecycle.py and booking.py."""

import uuid
from datetime import date, datetime, time, timedelta

from pydantic import ValidationError
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency, User
from app.modules.candidates.models import Candidate
from app.modules.scheduling import agency_settings, clock, lifecycle, offers, slots, stats
from app.modules.scheduling.models import (
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewStatus,
    Party,
)
from app.modules.scheduling.needs import _needs_rows
from app.modules.scheduling.schemas import (
    CandidateRef,
    GhostingOut,
    InterviewCountsOut,
    InterviewDetailOut,
    InterviewOut,
    InterviewView,
    NoticeOut,
    OfferOut,
    ParsedSlotOut,
    ParsedSlotsOut,
    ParseSlotsIn,
    PersonRef,
    RecruiterStatsOut,
    RescheduleIn,
    SchedulingSettingsIn,
    SchedulingSettingsOut,
    StatsOut,
)
from app.modules.scheduling.views import _interviews_out, _Lookup, offer_out
from app.modules.submissions.models import Submission

# --- settings ---------------------------------------------------------------------------------


def _agency(db: Session, agency_id: uuid.UUID, *, lock: bool = False) -> Agency:
    stmt = select(Agency).where(Agency.id == agency_id)
    agency = db.scalar(stmt.with_for_update() if lock else stmt)
    assert agency is not None
    return agency


def settings_view(tenant: TenantContext) -> SchedulingSettingsOut:
    agency = _agency(tenant.db, tenant.agency_id)
    return SchedulingSettingsOut(**agency_settings.load(agency).model_dump())


def update_settings(tenant: TenantContext, data: SchedulingSettingsIn) -> SchedulingSettingsOut:
    db = tenant.db
    fields = data.model_dump(exclude_unset=True)
    agency = _agency(db, tenant.agency_id, lock=True)
    stored = agency_settings.load(agency).model_dump() | {
        key: value for key, value in fields.items() if value is not None
    }
    try:
        agency_settings.store(agency, agency_settings.SchedulingSettings.model_validate(stored))
    except ValidationError as exc:
        raise DomainError(exc.errors()[0]["msg"].removeprefix("Value error, ")) from None
    log_activity(
        db,
        actor=tenant.actor,
        action="agency.scheduling_settings_updated",
        entity_type="agency",
        entity_id=agency.id,
        metadata={"fields": sorted(fields)},
    )
    db.commit()
    return settings_view(tenant)


def offer_detail(tenant: TenantContext, offer_id: uuid.UUID) -> OfferOut:
    return offer_out(tenant.db, offers.get(tenant.db, offer_id))


def offers_for_submission(tenant: TenantContext, submission_id: uuid.UUID) -> list[OfferOut]:
    db = tenant.db
    if db.get(Submission, submission_id) is None:
        raise NotFoundError("Submission not found.")
    rows = list(
        db.scalars(
            select(InterviewOffer)
            .where(InterviewOffer.submission_id == submission_id)
            .order_by(InterviewOffer.created_at.desc())
        )
    )
    lookup = _Lookup(db, list(rows))
    return [offer_out(db, row, lookup) for row in rows]


# --- interviews ---------------------------------------------------------------------------------


def get_interview(tenant: TenantContext, interview_id: uuid.UUID) -> Interview:
    interview = tenant.db.get(Interview, interview_id)
    if interview is None:
        raise NotFoundError("Interview not found.")
    return interview


def interview_detail(tenant: TenantContext, interview_id: uuid.UUID) -> InterviewDetailOut:
    db = tenant.db
    interview = get_interview(tenant, interview_id)
    (out,) = _interviews_out(db, tenant.agency_id, [interview])
    notices = db.scalars(
        select(InterviewNotice)
        .where(InterviewNotice.interview_id == interview.id)
        .order_by(InterviewNotice.created_at, InterviewNotice.id)
    )
    return InterviewDetailOut(
        **out.model_dump(),
        notices=[
            NoticeOut(
                kind=n.kind,
                audience=n.audience,
                channel=n.channel.value,
                address=n.address,
                sequence=n.sequence,
                status=n.status,
                detail=n.detail,
                sent_at=n.sent_at,
            )
            for n in notices
        ],
    )


def _filters(
    *,
    recruiter_id: uuid.UUID | None,
    job_id: uuid.UUID | None,
    candidate_id: uuid.UUID | None,
    status: InterviewStatus | None,
    date_from: date | None,
    date_to: date | None,
) -> list:
    conditions = []
    if recruiter_id:
        conditions.append(Interview.recruiter_user_id == recruiter_id)
    if job_id:
        conditions.append(Interview.job_id == job_id)
    if candidate_id:
        conditions.append(Interview.candidate_id == candidate_id)
    if status:
        conditions.append(Interview.status == status)
    if date_from:
        conditions.append(
            Interview.starts_at >= datetime.combine(date_from, time.min, clock.now().tzinfo)
        )
    if date_to:
        conditions.append(
            Interview.starts_at
            < datetime.combine(date_to + timedelta(days=1), time.min, clock.now().tzinfo)
        )
    return conditions


def list_interviews(
    tenant: TenantContext,
    view: InterviewView,
    *,
    recruiter_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
    status: InterviewStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[InterviewOut], int, InterviewCountsOut]:
    """Upcoming (soonest first) or past (latest first), with the counts for the tabs. A
    scheduled interview whose time has passed is "past" and waits for its outcome."""
    db, now = tenant.db, clock.now()
    upcoming = and_(Interview.status == InterviewStatus.SCHEDULED, Interview.ends_at >= now)
    where = _filters(
        recruiter_id=recruiter_id,
        job_id=job_id,
        candidate_id=candidate_id,
        status=status,
        date_from=date_from,
        date_to=date_to,
    )

    def count(extra: object) -> int:
        stmt = select(func.count()).select_from(Interview).where(extra, *where)
        return db.scalar(stmt) or 0

    n_upcoming, n_past = count(upcoming), count(~upcoming)
    chosen = upcoming if view == "upcoming" else ~upcoming
    order = (
        (Interview.starts_at, Interview.id)
        if view == "upcoming"
        else (Interview.starts_at.desc(), Interview.id)
    )
    rows = list(
        db.scalars(
            select(Interview).where(chosen, *where).order_by(*order).limit(limit).offset(offset)
        )
    )
    counts = InterviewCountsOut(
        upcoming=n_upcoming,
        needs_scheduling=len(
            _needs_rows(db, recruiter_id=recruiter_id, job_id=job_id, candidate_id=candidate_id)
        ),
        past=n_past,
    )
    total = n_upcoming if view == "upcoming" else n_past
    return _interviews_out(db, tenant.agency_id, rows), total, counts


# --- actions on an interview --------------------------------------------------------------------


def reschedule(tenant: TenantContext, interview_id: uuid.UUID, data: RescheduleIn) -> Interview:
    """Move an upcoming interview to a time agreed with the client."""
    db, now = tenant.db, clock.now()
    interview = lifecycle.lock_interview(db, interview_id)
    zone = data.timezone or interview.timezone
    start = slots.to_utc(data.starts_at, zone)
    minutes = data.duration_minutes or int(
        (interview.ends_at - interview.starts_at).total_seconds() // 60
    )
    lifecycle.reschedule(
        db,
        interview,
        starts_at=start,
        ends_at=start + timedelta(minutes=minutes),
        new_slot=None,
        by=Party.RECRUITER,
        actor=tenant.actor,
        now=now,
        zone=zone,
        location=data.location,
        meeting_link=data.meeting_link,
    )
    db.commit()
    return interview


def cancel(
    tenant: TenantContext, interview_id: uuid.UUID, reason: str | None, reoffer: bool
) -> Interview:
    db = tenant.db
    interview = lifecycle.lock_interview(db, interview_id)
    lifecycle.cancel(
        db,
        interview,
        by=Party.RECRUITER,
        reason=reason,
        reoffer=reoffer,
        actor=tenant.actor,
        now=clock.now(),
    )
    db.commit()
    return interview


def record_outcome(tenant: TenantContext, interview_id: uuid.UUID, outcome: str) -> Interview:
    db = tenant.db
    interview = lifecycle.lock_interview(db, interview_id)
    lifecycle.set_outcome(db, interview, outcome, user_id=tenant.user_id, now=clock.now())
    db.commit()
    return interview


def parse_slots(tenant: TenantContext, data: ParseSlotsIn) -> ParsedSlotsOut:
    """Read pasted times (rules only). The recruiter reviews them before offering."""
    agency = _agency(tenant.db, tenant.agency_id)
    zone = data.timezone or agency_settings.load(agency).default_timezone
    today = clock.now().astimezone(slots.zone(zone)).date()
    parsed = slots.parse_text(data.text, today)
    return ParsedSlotsOut(
        timezone=zone,
        slots=[
            ParsedSlotOut(starts_at=s.starts_at.strftime("%Y-%m-%dT%H:%M"), source=s.source)
            for s in parsed.slots
        ],
        skipped=parsed.skipped,
        duration_minutes=parsed.duration_minutes,
    )


# --- stats --------------------------------------------------------------------------------------


def stats_view(tenant: TenantContext, days: int) -> StatsOut:
    db, now = tenant.db, clock.now()
    since = now - timedelta(days=days)
    rows = stats.recruiter_stats(db, since, now + timedelta(days=days))
    users = {
        u.id: u for u in db.scalars(select(User).where(User.id.in_([r.recruiter_id for r in rows])))
    }
    ghosts = stats.ghosting_candidates(db, tenant.agency_id, now)
    names = {
        c.id: c.full_name
        for c in db.scalars(select(Candidate).where(Candidate.id.in_([g[0] for g in ghosts])))
    }
    return StatsOut(
        since=since,
        recruiters=[
            RecruiterStatsOut(
                recruiter=PersonRef(id=r.recruiter_id, name=users[r.recruiter_id].name),
                scheduled=r.scheduled,
                completed=r.completed,
                candidate_no_shows=r.candidate_no_shows,
                client_no_shows=r.client_no_shows,
                cancelled=r.cancelled,
            )
            for r in rows
        ],
        ghosting=[
            GhostingOut(candidate=CandidateRef(id=cid, full_name=names[cid]), no_shows=n)
            for cid, n in ghosts
        ],
    )
