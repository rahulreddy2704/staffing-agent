import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.modules.auth.schemas import InviterOut
from app.modules.candidates import normalize
from app.modules.candidates.models import (
    CandidateSource,
    CandidateStatus,
    ImportKind,
    ImportStatus,
    MatchReason,
    RateUnit,
    ResumeStatus,
    WorkAuthorization,
)


def _no_controls(value: str) -> str:
    if (normalize.clean_text(value) or "") != " ".join(value.split()):
        raise ValueError("must not contain control characters")
    return value


ShortText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=200), AfterValidator(_no_controls)
]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(_no_controls),
]


class ResumeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    candidate_id: uuid.UUID | None
    import_id: uuid.UUID | None
    version: int | None
    filename: str
    content_type: str
    file_size: int
    status: ResumeStatus
    match_reason: MatchReason | None
    error_message: str | None
    attempts: int
    can_retry: bool = False
    parsed_at: datetime | None
    created_at: datetime


class ResumeListOut(BaseModel):
    items: list[ResumeOut]


class ResumeDetailOut(ResumeOut):
    raw_text: str | None
    parsed: dict[str, Any] | None


class CandidateListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    title: str | None
    email: str | None
    phone: str | None
    city: str | None
    state: str | None
    country: str | None
    work_authorization: WorkAuthorization | None
    skills: list[str]
    years_experience: Decimal | None
    status: CandidateStatus
    source: CandidateSource
    last_contacted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CandidateListOut(BaseModel):
    items: list[CandidateListItem]
    total: int


class ProfileOut(BaseModel):
    """Read-only sections from the current resume."""

    work_history: list[dict[str, Any]]
    education: list[dict[str, Any]]
    certifications: list[dict[str, Any]]


class CandidateOut(CandidateListItem):
    emails: list[str]
    phones: list[str]
    linkedin_url: str | None
    summary: str | None
    rate_expectation: Decimal | None
    rate_unit: RateUnit | None
    availability: str | None
    source_detail: str | None
    sms_opt_in: bool
    email_opt_out: bool
    edited_fields: list[str]


class CandidateDetailOut(CandidateOut):
    resumes: list[ResumeOut]
    profile: ProfileOut | None


class CandidateUpdateIn(BaseModel):
    """Only the fields sent are changed. Send null to clear an optional field."""

    model_config = ConfigDict(extra="forbid")

    full_name: Name | None = None
    emails: list[str] | None = Field(default=None, max_length=10)
    phones: list[str] | None = Field(default=None, max_length=10)
    linkedin_url: str | None = Field(default=None, max_length=300)
    title: ShortText | None = None
    summary: str | None = Field(default=None, max_length=2000)
    city: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    state: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    country: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    work_authorization: WorkAuthorization | None = None
    skills: list[Annotated[str, StringConstraints(max_length=100)]] | None = Field(
        default=None, max_length=100
    )
    years_experience: Decimal | None = Field(default=None, ge=0, le=70, decimal_places=1)
    rate_expectation: Decimal | None = Field(default=None, ge=0, lt=10_000_000, decimal_places=2)
    rate_unit: RateUnit | None = None
    availability: ShortText | None = None
    status: CandidateStatus | None = None
    source_detail: ShortText | None = None
    sms_opt_in: bool | None = None
    email_opt_out: bool | None = None

    @field_validator("emails")
    @classmethod
    def _emails(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        bad = [v for v in values if v.strip() and normalize.normalize_email(v) is None]
        if bad:
            raise ValueError(f"not a valid email address: {bad[0][:100]}")
        return normalize.normalize_emails(list(values))

    @field_validator("phones")
    @classmethod
    def _phones(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        bad = [v for v in values if v.strip() and normalize.normalize_phone(v) is None]
        if bad:
            raise ValueError(f"not a valid phone number: {bad[0][:40]}")
        return normalize.normalize_phones(list(values))

    @field_validator("linkedin_url")
    @classmethod
    def _linkedin(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        url = normalize.normalize_linkedin(value)
        if url is None:
            raise ValueError("must be a linkedin.com/in/... profile URL")
        return url

    @model_validator(mode="after")
    def _checks(self) -> "CandidateUpdateIn":
        sent = self.model_fields_set
        for name in (
            "full_name",
            "emails",
            "phones",
            "skills",
            "status",
            "sms_opt_in",
            "email_opt_out",
        ):
            if name in sent and getattr(self, name) is None:
                raise ValueError(f"{name} can't be null")
        if ("rate_expectation" in sent) != ("rate_unit" in sent) or (
            (self.rate_expectation is None) != (self.rate_unit is None)
        ):
            raise ValueError("send rate_expectation and rate_unit together")
        return self

    def normalized_changes(self) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        for name in self.model_fields_set:
            value = getattr(self, name)
            if name == "skills":
                value = normalize.normalize_skills(list(value))
            elif name == "state":
                value = normalize.normalize_state(value)
            elif name == "country":
                value = normalize.normalize_country(value)
            elif name == "summary":
                value = normalize.clean_text(value, 2000)
            elif isinstance(value, str):
                value = normalize.clean_text(value) or None
            changes[name] = value
        return changes


class RejectedFileOut(BaseModel):
    filename: str
    reason: str


class ImportOut(BaseModel):
    id: uuid.UUID
    kind: ImportKind
    status: ImportStatus
    filename: str | None
    total: int
    created: int
    merged: int
    skipped: int
    failed: int
    queued: int
    duplicate: int
    error_message: str | None
    created_by: InviterOut | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class CsvFieldOut(BaseModel):
    field: str
    label: str
    multiple: bool


class ImportDetailOut(ImportOut):
    resumes: list[ResumeOut]
    row_errors: list[dict[str, Any]]
    preview: dict[str, Any]
    column_mapping: dict[str, Any]
    fields: list[CsvFieldOut]


class ImportListOut(BaseModel):
    items: list[ImportOut]


class UploadResultOut(BaseModel):
    candidate_import: ImportOut | None
    resumes: list[ResumeOut]
    rejected: list[RejectedFileOut]


class CsvStartIn(BaseModel):
    mapping: dict[Annotated[str, StringConstraints(max_length=100)], str | None] = Field(
        max_length=200
    )
