"""No-show tracking: what each recruiter's interviews and each candidate's record look like, and
the ghosting flag the follow-up nudges (C9) read. Counts come from the interviews table, so a
recruiter marking an outcome is all it takes."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.models import Agency
from app.modules.scheduling import agency_settings
from app.modules.scheduling.models import Interview, InterviewStatus, Party

WINDOW = timedelta(days=180)


@dataclass(frozen=True, slots=True)
class CandidateStats:
    completed: int = 0
    no_shows: int = 0
    cancelled: int = 0
    ghosting: bool = False


def _threshold(db: Session, agency_id: uuid.UUID) -> int:
    agency = db.get(Agency, agency_id)
    assert agency is not None
    return agency_settings.load(agency).no_show_flag_count


def candidate_stats(
    db: Session, agency_id: uuid.UUID, candidate_ids: list[uuid.UUID], now: datetime
) -> dict[uuid.UUID, CandidateStats]:
    """The last 180 days per candidate. `ghosting` is set at the agency's no-show count."""
    if not candidate_ids:
        return {}
    threshold = _threshold(db, agency_id)
    rows = db.execute(
        select(
            Interview.candidate_id,
            func.count().filter(Interview.status == InterviewStatus.COMPLETED),
            func.count().filter(Interview.status == InterviewStatus.NO_SHOW_CANDIDATE),
            func.count().filter(
                Interview.status == InterviewStatus.CANCELLED,
                Interview.cancelled_by == Party.CANDIDATE,
            ),
        )
        .where(Interview.candidate_id.in_(candidate_ids), Interview.starts_at >= now - WINDOW)
        .group_by(Interview.candidate_id)
    )
    result = {row[0]: CandidateStats(row[1], row[2], row[3], row[2] >= threshold) for row in rows}
    return {cid: result.get(cid, CandidateStats()) for cid in candidate_ids}


def ghosting_candidates(
    db: Session, agency_id: uuid.UUID, now: datetime
) -> list[tuple[uuid.UUID, int]]:
    """Candidates at or over the no-show threshold, most no-shows first. For nudges (C9)."""
    count = func.count()
    rows = db.execute(
        select(Interview.candidate_id, count)
        .where(
            Interview.status == InterviewStatus.NO_SHOW_CANDIDATE,
            Interview.starts_at >= now - WINDOW,
        )
        .group_by(Interview.candidate_id)
        .having(count >= _threshold(db, agency_id))
        .order_by(count.desc(), Interview.candidate_id)
    )
    return [(row[0], row[1]) for row in rows]


@dataclass(frozen=True, slots=True)
class RecruiterStats:
    recruiter_id: uuid.UUID
    scheduled: int
    completed: int
    candidate_no_shows: int
    client_no_shows: int
    cancelled: int


def recruiter_stats(db: Session, since: datetime, until: datetime) -> list[RecruiterStats]:
    """Each recruiter's interviews that started in the period, by outcome."""
    rows = db.execute(
        select(
            Interview.recruiter_user_id,
            func.count().filter(Interview.status == InterviewStatus.SCHEDULED),
            func.count().filter(Interview.status == InterviewStatus.COMPLETED),
            func.count().filter(Interview.status == InterviewStatus.NO_SHOW_CANDIDATE),
            func.count().filter(Interview.status == InterviewStatus.NO_SHOW_CLIENT),
            func.count().filter(Interview.status == InterviewStatus.CANCELLED),
        )
        .where(Interview.starts_at >= since, Interview.starts_at < until)
        .group_by(Interview.recruiter_user_id)
        .order_by(Interview.recruiter_user_id)
    )
    return [RecruiterStats(*row) for row in rows]
