"""Loads rows for output (candidates, jobs, clients and users in a few queries) and builds the
views for interviews and offers. No rules here: see offers.py and lifecycle.py."""

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.auth.models import User
from app.modules.candidates.models import Candidate
from app.modules.clients.models import Client
from app.modules.jobs.models import JobOrder
from app.modules.scheduling import clock, lifecycle, offers, stats
from app.modules.scheduling.models import Interview, InterviewOffer, InterviewStatus
from app.modules.scheduling.schemas import (
    CandidateRef,
    CandidateStatsOut,
    ClientRef,
    InterviewOut,
    JobRef,
    LinkOut,
    OfferOut,
    PersonRef,
    SlotOut,
)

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
