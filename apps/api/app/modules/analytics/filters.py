"""The filters every analytics endpoint takes (C7): a date range, a recruiter, a client and a job.

The range is whole UTC days, both ends included. The recruiter is the job order's owner (the
recruiter responsible for it); the work-done table, which counts what a person did, uses the
recruiter as the actor instead. Only client job orders count: a requirement belongs to Bench
Sales. No HTTP here.
"""

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

from sqlalchemy.sql.elements import ColumnElement

from app.core.errors import DomainError
from app.modules.jobs.models import JobKind, JobOrder

DEFAULT_DAYS = 30
MAX_DAYS = 366
# Dates outside this are mistakes, and the far ones overflow a datetime.
EARLIEST = date(2000, 1, 1)
LATEST = date(2100, 12, 31)
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
FAR_FUTURE = datetime(2200, 1, 1, tzinfo=UTC)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), UTC)


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


@dataclass(frozen=True)
class Filters:
    start: datetime  # inclusive: 00:00 UTC of the first day
    end: datetime  # exclusive: 00:00 UTC of the day after the last day
    recruiter_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None
    job_id: uuid.UUID | None = None

    @property
    def first_day(self) -> date:
        return self.start.date()

    @property
    def last_day(self) -> date:
        return (self.end - timedelta(days=1)).date()

    @property
    def weeks(self) -> list[date]:
        """The Mondays of every week the range touches."""
        first, last = monday_of(self.first_day), monday_of(self.last_day)
        return [first + timedelta(weeks=n) for n in range(((last - first).days // 7) + 1)]

    def everything(self) -> "Filters":
        """The same recruiter, client and job over all time (for a job's own counts)."""
        return replace(self, start=EPOCH, end=FAR_FUTURE)

    def job_conditions(self, *, owner: bool = True) -> list[ColumnElement[bool]]:
        """SQL on job_orders: client job orders that match the filters. `owner=False` leaves
        the recruiter out, for the table that counts a person's own actions."""
        conditions = [JobOrder.kind == JobKind.CLIENT_JOB_ORDER]
        if owner and self.recruiter_id is not None:
            conditions.append(JobOrder.owner_user_id == self.recruiter_id)
        if self.client_id is not None:
            conditions.append(JobOrder.client_id == self.client_id)
        if self.job_id is not None:
            conditions.append(JobOrder.id == self.job_id)
        return conditions


def resolve(
    first: date | None = None,
    last: date | None = None,
    *,
    recruiter_id: uuid.UUID | None = None,
    client_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
) -> Filters:
    """The last 30 days (today included) unless the caller picks a range."""
    last = last or datetime.now(UTC).date()
    if not EARLIEST <= last <= LATEST:
        raise DomainError(f"Pick dates between {EARLIEST.year} and {LATEST.year}.")
    first = first or max(EARLIEST, last - timedelta(days=DEFAULT_DAYS - 1))
    if not EARLIEST <= first <= LATEST:
        raise DomainError(f"Pick dates between {EARLIEST.year} and {LATEST.year}.")
    if first > last:
        raise DomainError("The start date is after the end date.")
    if (last - first).days + 1 > MAX_DAYS:
        raise DomainError(f"Pick a range of {MAX_DAYS} days or fewer.")
    return Filters(
        start=_midnight(first),
        end=_midnight(last + timedelta(days=1)),
        recruiter_id=recruiter_id,
        client_id=client_id,
        job_id=job_id,
    )


def week_range(week_start: date) -> Filters:
    """One Monday-to-Sunday week, for the weekly email."""
    return resolve(week_start, week_start + timedelta(days=6))
