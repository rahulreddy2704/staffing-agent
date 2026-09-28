import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.modules.auth.schemas import InviterOut
from app.modules.candidates import normalize
from app.modules.candidates.models import RateUnit, WorkAuthorization
from app.modules.clients.schemas import ClientRef
from app.modules.jobs.models import (
    EmploymentType,
    JobPriority,
    JobSource,
    JobStatus,
    ParseStatus,
    RemoteType,
)

MAX_JOB_TEXT = 60_000

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Place = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Skill = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Money = Annotated[Decimal, Field(ge=0, lt=10_000_000, decimal_places=2)]


class JobRequirementsIn(BaseModel):
    """Requirement fields shared by manual create and edit. Only fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
        | None
    ) = None
    must_have_skills: list[Skill] | None = Field(default=None, max_length=40)
    nice_to_have_skills: list[Skill] | None = Field(default=None, max_length=40)
    min_years_experience: Annotated[Decimal, Field(ge=0, le=70, decimal_places=1)] | None = None
    city: Place | None = None
    state: Place | None = None
    country: Place | None = None
    remote_type: RemoteType | None = None
    employment_type: EmploymentType | None = None
    duration_text: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
    ) = None
    start_date: date | None = None
    openings: Annotated[int, Field(ge=1, le=500)] | None = None
    bill_rate: Money | None = None
    pay_rate_min: Money | None = None
    pay_rate_max: Money | None = None
    rate_unit: RateUnit | None = None
    work_auth_allowed: list[WorkAuthorization] | None = Field(default=None, max_length=10)
    c2c_allowed: bool | None = None
    interview_process: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None
    ) = None
    client_id: uuid.UUID | None = None
    owner_user_id: uuid.UUID | None = None
    priority: JobPriority | None = None
    received_at: datetime | None = None
    description_raw: Annotated[str, StringConstraints(max_length=MAX_JOB_TEXT)] | None = None

    @field_validator("must_have_skills", "nice_to_have_skills")
    @classmethod
    def _skills(cls, values: list[str] | None) -> list[str] | None:
        return None if values is None else normalize.normalize_skills(list(values))

    @field_validator("received_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("include a time zone offset")
        return value


class JobCreateIn(JobRequirementsIn):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class JobUpdateIn(JobRequirementsIn):
    # draft -> active goes through POST /jobs/{id}/activate (it checks the job is complete).
    status: JobStatus | None = None


class JobPasteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=30, max_length=MAX_JOB_TEXT)
    ]
    client_id: uuid.UUID | None = None
    priority: JobPriority = JobPriority.NORMAL


class JobListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    status: JobStatus
    priority: JobPriority
    source: JobSource
    client: ClientRef | None
    owner: InviterOut | None
    received_at: datetime
    city: str | None
    state: str | None
    remote_type: RemoteType | None
    employment_type: EmploymentType | None
    openings: int
    must_have_skills: list[str]
    parse_status: ParseStatus | None
    created_at: datetime
    updated_at: datetime


class JobListOut(BaseModel):
    items: list[JobListItem]
    total: int


class IntakeEmailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_email: str | None
    from_name: str | None
    subject: str | None
    received_at: datetime
    attachment_names: list[str]
    spf: str | None


class JobDetailOut(JobListItem):
    nice_to_have_skills: list[str]
    min_years_experience: Decimal | None
    country: str | None
    duration_text: str | None
    start_date: date | None
    bill_rate: Decimal | None
    pay_rate_min: Decimal | None
    pay_rate_max: Decimal | None
    rate_unit: RateUnit | None
    work_auth_allowed: list[WorkAuthorization]
    c2c_allowed: bool | None
    interview_process: str | None
    description_raw: str | None
    parse_error: str | None
    parsed_at: datetime | None
    prompt_id: str | None
    edited_fields: list[str]
    activated_at: datetime | None
    closed_at: datetime | None
    # The client the parse named when no existing client matched (offer to create it).
    suggested_client_name: str | None = None
    intake_email: IntakeEmailOut | None = None
    # What still blocks activation (empty when the job can be activated).
    activation_problems: list[str] = []


class IntakeAddressOut(BaseModel):
    address: str
    # False until INBOUND_WEBHOOK_SECRET is set (emails to the address aren't received).
    enabled: bool
