import uuid
from datetime import date, datetime

from pydantic import BaseModel


class StageOut(BaseModel):
    key: str
    label: str
    count: int
    # This stage over the one before it; null when the one before is empty.
    of_previous: float | None


class WeekPointOut(BaseModel):
    week: date  # the Monday
    submittals: int
    median_seconds: float | None


class TimeToSubmitOut(BaseModel):
    """Seconds from a job order's arrival to its submittal being sent, for the submittals that
    went out in the range."""

    count: int
    median_seconds: float | None
    average_seconds: float | None
    fastest_seconds: int | None
    slowest_seconds: int | None
    within_30_minutes: int
    weekly: list[WeekPointOut]


class RecruiterWeeksOut(BaseModel):
    id: uuid.UUID | None
    name: str
    weeks: list[int]  # one per week in SubmittalsByRecruiterOut.weeks
    total: int


class SubmittalsByRecruiterOut(BaseModel):
    weeks: list[date]
    rows: list[RecruiterWeeksOut]


class RateRowOut(BaseModel):
    key: str  # the channel, or the template id ("none" for no template)
    label: str
    channel: str | None
    contacted: int
    replied: int
    rate: float | None


class UnsubmittedJobOut(BaseModel):
    id: uuid.UUID
    title: str | None
    client: str | None
    owner_id: uuid.UUID | None
    owner: str | None
    status: str
    received_at: datetime
    hours_open: int
    pending_submittals: int


class UnsubmittedJobsOut(BaseModel):
    total: int
    items: list[UnsubmittedJobOut]


class WorkDoneRowOut(BaseModel):
    user_id: uuid.UUID
    name: str
    messages: int
    matches_reviewed: int
    submittals_made: int
    submittals_approved: int
    total: int


class PersonOut(BaseModel):
    id: uuid.UUID
    name: str


class JobOptionOut(BaseModel):
    id: uuid.UUID
    title: str | None
    client: str | None


class OptionsOut(BaseModel):
    recruiters: list[PersonOut]
    clients: list[PersonOut]
    jobs: list[JobOptionOut]


class RangeOut(BaseModel):
    start: date
    end: date
    recruiter_id: uuid.UUID | None
    client_id: uuid.UUID | None
    job_id: uuid.UUID | None


class AgencyDashboardOut(BaseModel):
    generated_at: datetime
    range: RangeOut
    funnel: list[StageOut]
    time_to_submit: TimeToSubmitOut
    submittals_by_recruiter: SubmittalsByRecruiterOut
    response_by_channel: list[RateRowOut]
    response_by_template: list[RateRowOut]
    jobs_without_submittal: UnsubmittedJobsOut
    work_done: list[WorkDoneRowOut]
    options: OptionsOut


# --- The recruiter view ---------------------------------------------------------------------


class MyJobOut(BaseModel):
    id: uuid.UUID
    title: str | None
    client: str | None
    status: str
    received_at: datetime
    hours_open: int
    # Distinct candidate and job pairs per funnel stage, all time (key: StageOut.key).
    stages: dict[str, int]
    matches_to_review: int
    pending_submittals: int


class QueueSubmittalOut(BaseModel):
    id: uuid.UUID
    candidate: str
    job_id: uuid.UUID
    job_title: str | None
    client: str | None
    waiting_since: datetime


class QueueReplyOut(BaseModel):
    thread_id: uuid.UUID
    candidate: str | None
    channel: str
    job_id: uuid.UUID | None
    job_title: str | None
    label: str | None
    last_inbound_at: datetime | None


class QueueMatchOut(BaseModel):
    job_id: uuid.UUID
    job_title: str | None
    client: str | None
    to_review: int
    best_score: int


class QueueSubmittalsOut(BaseModel):
    total: int
    items: list[QueueSubmittalOut]


class QueueRepliesOut(BaseModel):
    total: int
    items: list[QueueReplyOut]


class QueueMatchesOut(BaseModel):
    total: int
    items: list[QueueMatchOut]


class QueueOut(BaseModel):
    submittals: QueueSubmittalsOut
    replies: QueueRepliesOut
    matches: QueueMatchesOut


class MyViewOut(BaseModel):
    generated_at: datetime
    recruiter: PersonOut
    range: RangeOut
    jobs: list[MyJobOut]
    queue: QueueOut
    funnel: list[StageOut]
    time_to_submit: TimeToSubmitOut
    response_by_channel: list[RateRowOut]
    work_done: list[WorkDoneRowOut]
    options: OptionsOut
