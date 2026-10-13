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
from app.modules.clients.models import Client
from app.modules.jobs.models import JobOrder
from app.modules.scheduling import agency_settings, clock, lifecycle, offers, slots, stats
from app.modules.scheduling.models import (
    Interview,
    InterviewNotice,
    InterviewOffer,
    InterviewStatus,
    OfferStatus,
    Party,
)
from app.modules.scheduling.schemas import (
    CandidateRef,
    CandidateStatsOut,
    ClientRef,
    GhostingOut,
    InterviewCountsOut,
    InterviewDetailOut,
    InterviewOut,
    InterviewView,
    JobRef,
    LinkOut,
    NeedsReason,
    NeedsSchedulingOut,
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
    SlotOut,
    StatsOut,
)
from app.modules.submissions.models import Submission, SubmissionStatus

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


# --- loading rows for output --------------------------------------------------------------------


class _Lookup:
    """Candidates, jobs, clients and users for a page of rows, in four queries."""

    def __init__(self, db: Session, rows: list[object]) -> None:
        def ids(name: str) -> set[uuid.UUID]:
            return {v for row in rows if (v := getattr(row, name, None)) is not None}

        self.candidates = {
            c.id: c
            for c in db.scalars(select(Candidate).where(Candidate.id.in_(ids("candidate_id"))))
        }
        self.jobs = {
            j.id: j for j in db.scalars(select(JobOrder).where(JobOrder.id.in_(ids("job_id"))))
        }
        client_ids = {j.client_id for j in self.jobs.values() if j.client_id}
        self.clients = {
            c.id: c for c in db.scalars(select(Client).where(Client.id.in_(client_ids)))
        }
        user_ids = ids("recruiter_user_id") | ids("created_by_user_id")
        self.users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids)))}

    def candidate(self, candidate_id: uuid.UUID) -> CandidateRef:
        row = self.candidates[candidate_id]
        return CandidateRef(id=row.id, full_name=row.full_name)

    def job(self, job_id: uuid.UUID) -> JobRef:
        return JobRef(id=job_id, title=self.jobs[job_id].title)

    def client(self, job_id: uuid.UUID) -> ClientRef | None:
        client_id = self.jobs[job_id].client_id
        row = self.clients.get(client_id) if client_id else None
        return ClientRef(id=row.id, name=row.name) if row else None

    def person(self, user_id: uuid.UUID | None) -> PersonRef | None:
        row = self.users.get(user_id) if user_id else None
        return PersonRef(id=row.id, name=row.name) if row else None


def _stats_out(value: stats.CandidateStats) -> CandidateStatsOut:
    return CandidateStatsOut(
        completed=value.completed,
        no_shows=value.no_shows,
        cancelled=value.cancelled,
        ghosting=value.ghosting,
    )


def _interview_out(
    interview: Interview,
    lookup: _Lookup,
    candidate_stats: dict[uuid.UUID, stats.CandidateStats],
    now: datetime,
) -> InterviewOut:
    recruiter = lookup.person(interview.recruiter_user_id)
    assert recruiter is not None
    synced = (
        interview.calendar_synced_sequence is not None
        and interview.calendar_synced_sequence >= interview.sequence
    )
    return InterviewOut(
        id=interview.id,
        submission_id=interview.submission_id,
        offer_id=interview.offer_id,
        status=interview.status,
        interview_type=interview.interview_type,
        starts_at=interview.starts_at,
        ends_at=interview.ends_at,
        timezone=interview.timezone,
        location=interview.location,
        meeting_link=interview.meeting_link,
        notes=interview.notes,
        client_contact_name=interview.client_contact_name,
        client_contact_email=interview.client_contact_email,
        candidate=lookup.candidate(interview.candidate_id),
        job=lookup.job(interview.job_id),
        client=lookup.client(interview.job_id),
        recruiter=recruiter,
        booked_by=interview.booked_by,
        cancelled_by=interview.cancelled_by,
        cancel_reason=interview.cancel_reason,
        sequence=interview.sequence,
        calendar_provider=interview.calendar_provider,
        calendar_synced=synced,
        calendar_error=interview.calendar_error,
        awaiting_outcome=interview.status is InterviewStatus.SCHEDULED and interview.ends_at < now,
        candidate_stats=_stats_out(
            candidate_stats.get(interview.candidate_id, stats.CandidateStats())
        ),
        created_at=interview.created_at,
    )


def _interviews_out(db: Session, agency_id: uuid.UUID, rows: list[Interview]) -> list[InterviewOut]:
    now = clock.now()
    lookup = _Lookup(db, list(rows))
    candidate_stats = stats.candidate_stats(db, agency_id, [r.candidate_id for r in rows], now)
    return [_interview_out(row, lookup, candidate_stats, now) for row in rows]


def offer_out(db: Session, offer: InterviewOffer, lookup: _Lookup | None = None) -> OfferOut:
    now = clock.now()
    lookup = lookup or _Lookup(db, [offer])
    available = {s.id for s in lifecycle.available_slots(db, offer, now)}
    sent = offer.link_message_id is not None
    return OfferOut(
        id=offer.id,
        submission_id=offer.submission_id,
        status=offers.effective_status(offer, now),
        candidate=lookup.candidate(offer.candidate_id),
        job=lookup.job(offer.job_id),
        interview_type=offer.interview_type,
        duration_minutes=offer.duration_minutes,
        timezone=offer.timezone,
        meeting_link=offer.meeting_link,
        location=offer.location,
        notes=offer.notes,
        client_contact_name=offer.client_contact_name,
        client_contact_email=offer.client_contact_email,
        expires_at=offer.expires_at,
        created_at=offer.created_at,
        created_by=lookup.person(offer.created_by_user_id),
        link=LinkOut(
            sent=sent,
            channel=offer.link_channel.value if offer.link_channel else None,
            block_reason=offer.link_block_reason,
            block_text=None if sent else offers.blocked_text(offer.link_block_reason),
        ),
        other_times_requested_at=offer.other_times_requested_at,
        other_times_note=offer.other_times_note,
        slots=[
            SlotOut(
                id=s.id,
                starts_at=s.starts_at,
                ends_at=s.ends_at,
                status=s.status,
                available=s.id in available,
            )
            for s in offers.slots_of(db, offer.id)
        ],
    )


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


# --- needs scheduling ---------------------------------------------------------------------------


def _reason(offer: InterviewOffer, now: datetime) -> NeedsReason:
    if offer.other_times_requested_at is not None:
        return "other_times_requested"
    if offer.expires_at <= now:
        return "offer_expired"
    if offer.link_message_id is None:
        return "link_not_sent"
    return "awaiting_candidate"


def _needs_rows(
    db: Session,
    *,
    recruiter_id: uuid.UUID | None,
    job_id: uuid.UUID | None,
    candidate_id: uuid.UUID | None,
) -> list[tuple[Submission, InterviewOffer | None, NeedsReason, datetime]]:
    """Submissions in line for an interview with nothing booked: an open offer waiting on the
    candidate (or expired, or asked for other times), or a client who asked for an interview
    that nobody offered times for."""
    now = clock.now()
    booked = select(Interview.submission_id).where(
        Interview.status.in_((InterviewStatus.SCHEDULED, InterviewStatus.COMPLETED))
    )
    result: list[tuple[Submission, InterviewOffer | None, NeedsReason, datetime]] = []
    open_stmt = (
        select(InterviewOffer, Submission)
        .join(Submission, Submission.id == InterviewOffer.submission_id)
        .where(
            InterviewOffer.status == OfferStatus.OPEN,
            Submission.id.not_in(booked),
            Submission.status.in_(lifecycle.LIVE),
        )
    )
    if recruiter_id:
        open_stmt = open_stmt.where(InterviewOffer.created_by_user_id == recruiter_id)
    if job_id:
        open_stmt = open_stmt.where(InterviewOffer.job_id == job_id)
    if candidate_id:
        open_stmt = open_stmt.where(InterviewOffer.candidate_id == candidate_id)
    with_offer = set()
    for offer, submission in db.execute(open_stmt):
        with_offer.add(submission.id)
        result.append((submission, offer, _reason(offer, now), offer.created_at))
    wanted = (
        select(Submission)
        .join(JobOrder, JobOrder.id == Submission.job_id)
        .where(
            Submission.status == SubmissionStatus.INTERVIEW,
            Submission.id.not_in(booked),
            Submission.id.not_in(
                select(InterviewOffer.submission_id).where(
                    InterviewOffer.status == OfferStatus.OPEN
                )
            ),
        )
    )
    if recruiter_id:
        wanted = wanted.where(JobOrder.owner_user_id == recruiter_id)
    if job_id:
        wanted = wanted.where(Submission.job_id == job_id)
    if candidate_id:
        wanted = wanted.where(Submission.candidate_id == candidate_id)
    for submission in db.scalars(wanted):
        if submission.id not in with_offer:
            result.append((submission, None, "no_times", submission.status_changed_at))
    result.sort(key=lambda row: (row[3], row[0].id))
    return result


def needs_scheduling(
    tenant: TenantContext,
    *,
    recruiter_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    candidate_id: uuid.UUID | None = None,
) -> list[NeedsSchedulingOut]:
    db = tenant.db
    rows = _needs_rows(db, recruiter_id=recruiter_id, job_id=job_id, candidate_id=candidate_id)
    lookup = _Lookup(db, [r[0] for r in rows] + [r[1] for r in rows if r[1] is not None])
    return [
        NeedsSchedulingOut(
            submission_id=submission.id,
            candidate=lookup.candidate(submission.candidate_id),
            job=lookup.job(submission.job_id),
            client=lookup.client(submission.job_id),
            reason=reason,
            since=since,
            offer=offer_out(db, offer, lookup) if offer else None,
        )
        for submission, offer, reason, since in rows
    ]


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
