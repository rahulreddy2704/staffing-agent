"""The bench dashboard (BS6): where every consultant stands and how productive the team is, over
the last 7, 14 or 30 days. No HTTP here. Bench cost is left out on purpose (no cost data).

- On the bench: bench status on bench, marketing, submitted or interviewing (paused and placed
  aren't); days on bench as average, median, longest and aging buckets; per marketing owner.
- Submissions: those that went out in the period (applied_at), per day, per consultant per
  day and per recruiter per day.
- Requirements: external requirements received in the period, per source per day, and the
  C2C share (BS2's c2c_allowed IS TRUE).
- Funnel: of the submissions sent in the period, how many reached interview and placement
  (the milestones, so an interview that ended in a rejection still counts).
- Alert: consultants being marketed for 3 days or more with no submission in the last 3 days.
- Vendors: per vendor, for submissions sent in the period (submissions/stats.py).
Days are UTC dates.
"""

import statistics
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import IntEnum

from sqlalchemy import Date, cast, func, select
from sqlalchemy.orm import Session

from app.core.csv_export import to_csv
from app.modules.auth.models import User
from app.modules.candidates.models import BenchStatus, Candidate
from app.modules.jobs.models import JobKind, JobOrder, JobSource
from app.modules.sources.models import Source
from app.modules.submissions.board import follow_up_due
from app.modules.submissions.models import Submission
from app.modules.submissions.stats import VendorStats, vendor_stats


class Period(IntEnum):
    """The periods the dashboard offers, in days."""

    WEEK = 7
    TWO_WEEKS = 14
    MONTH = 30


ON_THE_BENCH = (
    BenchStatus.ON_BENCH,
    BenchStatus.MARKETING,
    BenchStatus.SUBMITTED,
    BenchStatus.INTERVIEWING,
)
MARKETED = (BenchStatus.ON_BENCH, BenchStatus.MARKETING)
QUIET_DAYS = 3
# (label, lowest days, highest days or None)
AGING = (
    ("0-15 days", 0, 15),
    ("16-30 days", 16, 30),
    ("31-60 days", 31, 60),
    ("61+ days", 61, None),
)
SOURCE_LABELS = {
    JobSource.PASTE: "Pasted",
    JobSource.EMAIL: "Forwarded email",
    JobSource.MANUAL: "Entered by hand",
    JobSource.INBOX: "Vendor inbox",
    JobSource.BOARD: "Job board",
}


@dataclass
class OwnerRow:
    owner_id: uuid.UUID | None
    owner: str
    consultants: int
    average_days: float | None


@dataclass
class PersonRow:
    id: uuid.UUID
    name: str
    submissions: int
    per_day: float


@dataclass
class ConsultantRow:
    id: uuid.UUID
    name: str
    bench_status: BenchStatus
    owner: str | None
    days_on_bench: int | None
    submissions: int
    interviews: int
    last_submitted_at: datetime | None


@dataclass
class SourceRow:
    source: str
    requirements: int
    c2c: int
    per_day: float


@dataclass
class DayRow:
    day: date
    requirements: int
    c2c: int
    submissions: int


@dataclass
class Dashboard:
    days: int
    since: datetime
    generated_at: datetime
    on_bench: int
    by_status: dict[str, int]
    average_days: float | None
    median_days: float | None
    longest_days: int | None
    aging: dict[str, int]
    by_owner: list[OwnerRow]
    submissions: int
    submissions_per_day: float
    submissions_per_consultant_per_day: float | None
    by_recruiter: list[PersonRow]
    consultants: list[ConsultantRow]
    requirements: int
    c2c_requirements: int
    by_source: list[SourceRow]
    by_day: list[DayRow]
    interviews: int
    placements: int
    quiet: list[ConsultantRow] = field(default_factory=list)
    vendors: list[VendorStats] = field(default_factory=list)
    follow_ups_due: int = 0

    @property
    def c2c_share(self) -> float | None:
        return self.c2c_requirements / self.requirements if self.requirements else None

    @property
    def interview_rate(self) -> float | None:
        return self.interviews / self.submissions if self.submissions else None

    @property
    def placement_rate(self) -> float | None:
        return self.placements / self.submissions if self.submissions else None


def _days(since: date, today: date) -> int:
    return max(0, (today - since).days)


def _per(count: int, days: int) -> float:
    return round(count / days, 2) if days else 0.0


def build(db: Session, *, days: Period, now: datetime | None = None) -> Dashboard:
    now = now or datetime.now(UTC)
    today = now.date()
    since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time(), UTC)

    bench = list(
        db.execute(
            select(Candidate, User.name)
            .outerjoin(User, User.id == Candidate.marketing_owner_user_id)
            .where(Candidate.is_bench.is_(True))
        )
    )
    by_status = {status.value: 0 for status in BenchStatus}
    waiting: list[tuple[Candidate, str | None, int]] = []
    for candidate, owner in bench:
        status = BenchStatus(candidate.bench_status or BenchStatus.ON_BENCH)
        by_status[status.value] += 1
        if status in ON_THE_BENCH and candidate.bench_since is not None:
            waiting.append((candidate, owner, _days(candidate.bench_since, today)))
    day_counts = [d for _, _, d in waiting]
    aging = {
        label: sum(1 for d in day_counts if d >= low and (high is None or d <= high))
        for label, low, high in AGING
    }
    owners: dict[uuid.UUID | None, tuple[str, list[int]]] = {}
    for candidate, owner, d in waiting:
        key = candidate.marketing_owner_user_id
        owners.setdefault(key, (owner or "No owner", []))[1].append(d)
    by_owner = sorted(
        (
            OwnerRow(key, name, len(values), round(statistics.fmean(values), 1))
            for key, (name, values) in owners.items()
        ),
        key=lambda row: (-row.consultants, row.owner),
    )

    sent = Submission.applied_at >= since
    per_candidate = {
        candidate_id: (count, interviews)
        for candidate_id, count, interviews in db.execute(
            select(Submission.candidate_id, func.count(), func.count(Submission.interviewed_at))
            .where(sent)
            .group_by(Submission.candidate_id)
        )
    }
    last_sent = dict(
        db.execute(
            select(Submission.candidate_id, func.max(Submission.applied_at)).group_by(
                Submission.candidate_id
            )
        ).all()
    )
    total, interviews, placements = db.execute(
        select(
            func.count(), func.count(Submission.interviewed_at), func.count(Submission.placed_at)
        ).where(sent)
    ).one()
    recruiters = db.execute(
        select(User.id, User.name, func.count(Submission.id))
        .join(User, User.id == Submission.applied_by_user_id)
        .where(sent)
        .group_by(User.id, User.name)
        .order_by(func.count(Submission.id).desc(), User.name)
    )

    consultants = sorted(
        (
            ConsultantRow(
                candidate.id,
                candidate.full_name,
                BenchStatus(candidate.bench_status or BenchStatus.ON_BENCH),
                owner,
                d,
                per_candidate.get(candidate.id, (0, 0))[0],
                per_candidate.get(candidate.id, (0, 0))[1],
                last_sent.get(candidate.id),
            )
            for candidate, owner, d in waiting
        ),
        key=lambda row: (-(row.days_on_bench or 0), row.name),
    )
    quiet_since = now - timedelta(days=QUIET_DAYS)
    quiet = [
        row
        for row in consultants
        if row.bench_status in MARKETED
        and (row.days_on_bench or 0) >= QUIET_DAYS
        and (row.last_submitted_at is None or row.last_submitted_at < quiet_since)
    ]

    requirement = (JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT) & (JobOrder.received_at >= since)
    c2c = func.count().filter(JobOrder.c2c_allowed.is_(True))
    requirements, c2c_requirements = db.execute(select(func.count(), c2c).where(requirement)).one()
    by_source = [
        SourceRow(name or SOURCE_LABELS.get(kind, "Other"), count, c2c_count, _per(count, days))
        for name, kind, count, c2c_count in db.execute(
            select(Source.name, JobOrder.source, func.count(), c2c)
            .outerjoin(Source, Source.id == JobOrder.source_id)
            .where(requirement)
            .group_by(Source.name, JobOrder.source)
            .order_by(func.count().desc())
        )
    ]
    day = cast(func.timezone("UTC", JobOrder.received_at), Date)
    found = {d: (count, c2c_count) for d, count, c2c_count in db.execute(
        select(day, func.count(), c2c).where(requirement).group_by(day)
    )}  # fmt: skip
    sent_day = cast(func.timezone("UTC", Submission.applied_at), Date)
    submitted = dict(
        db.execute(select(sent_day, func.count()).where(sent).group_by(sent_day)).all()
    )
    by_day = [
        DayRow(d, *found.get(d, (0, 0)), submitted.get(d, 0))
        for d in (since.date() + timedelta(days=n) for n in range(days))
    ]

    return Dashboard(
        days=days,
        since=since,
        generated_at=now,
        on_bench=len(waiting),
        by_status=by_status,
        average_days=round(statistics.fmean(day_counts), 1) if day_counts else None,
        median_days=float(statistics.median(day_counts)) if day_counts else None,
        longest_days=max(day_counts) if day_counts else None,
        aging=aging,
        by_owner=by_owner,
        submissions=total,
        submissions_per_day=_per(total, days),
        # Only the submissions of consultants on the bench now, over those consultants.
        submissions_per_consultant_per_day=(
            round(sum(row.submissions for row in consultants) / days / len(waiting), 3)
            if waiting
            else None
        ),
        by_recruiter=[PersonRow(uid, name, n, _per(n, days)) for uid, name, n in recruiters],
        consultants=consultants,
        requirements=requirements,
        c2c_requirements=c2c_requirements,
        by_source=by_source,
        by_day=by_day,
        interviews=interviews,
        placements=placements,
        quiet=quiet,
        vendors=vendor_stats(db, since=since),
        follow_ups_due=db.scalar(select(func.count()).where(follow_up_due(now))) or 0,
    )


CSV_HEADER = (
    "Consultant", "Bench status", "Marketing owner", "Days on bench", "Submissions",
    "Interviews", "Last submitted",
)  # fmt: skip


def to_rows_csv(dashboard: Dashboard) -> bytes:
    """One row per consultant on the bench, with the period's submissions and interviews."""
    return to_csv(
        CSV_HEADER,
        (
            (
                row.name,
                row.bench_status.value.replace("_", " "),
                row.owner,
                row.days_on_bench,
                row.submissions,
                row.interviews,
                row.last_submitted_at,
            )
            for row in dashboard.consultants
        ),
    )
