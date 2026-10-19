import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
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
    BenchStatus,
    CandidateSource,
    CandidateStatus,
    ConsentSource,
    ImportKind,
    ImportStatus,
    MatchReason,
    RateUnit,
    ResumeStatus,
    TaxTerm,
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


class ResumeScannerOut(BaseModel):
    # False: no virus scanner is set up. Uploads are refused outside development.
    enabled: bool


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
    is_bench: bool
    bench_status: BenchStatus | None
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
    # Evidence of the last SMS consent given (kept after an opt-out).
    sms_consent_source: ConsentSource | None
    sms_consent_at: datetime | None
    email_opt_out: bool
    edited_fields: list[str]
    # Bench Sales (BS0)
    bench_since: date | None
    days_on_bench: int | None
    visa_expiry: date | None
    target_rate_min: Decimal | None
    target_rate_max: Decimal | None
    target_rate_unit: RateUnit | None
    tax_terms_ok: list[TaxTerm]
    relocation_ok: bool | None
    preferred_locations: list[str]
    remote_only: bool
    marketing_owner: InviterOut | None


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
    # Bench Sales (BS0). Adding to the bench defaults the status to on_bench and the date to today.
    is_bench: bool | None = None
    bench_status: BenchStatus | None = None
    bench_since: date | None = None
    visa_expiry: date | None = None
    target_rate_min: Decimal | None = Field(default=None, ge=0, lt=10_000_000, decimal_places=2)
    target_rate_max: Decimal | None = Field(default=None, ge=0, lt=10_000_000, decimal_places=2)
    target_rate_unit: RateUnit | None = None
    tax_terms_ok: list[TaxTerm] | None = Field(default=None, max_length=3)
    relocation_ok: bool | None = None
    preferred_locations: list[ShortText] | None = Field(default=None, max_length=10)
    remote_only: bool | None = None
    marketing_owner_user_id: uuid.UUID | None = None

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
            "is_bench",
            "tax_terms_ok",
            "preferred_locations",
            "remote_only",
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
            if isinstance(value, StrEnum):  # a StrEnum is a str: keep the enum
                pass
            elif name == "skills":
                value = normalize.normalize_skills(list(value))
            elif name == "state":
                value = normalize.normalize_state(value)
            elif name == "country":
                value = normalize.normalize_country(value)
            elif name == "summary":
                value = normalize.clean_text(value, 2000)
            elif name == "tax_terms_ok":
                value = sorted({TaxTerm(term).value for term in value})
            elif name == "preferred_locations":
                value = normalize.unique([v for v in map(normalize.clean_text, value) if v])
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
    # "I confirm our agency holds the written consent required to text these people."
    # Without it, a mapped SMS opt-in column is ignored.
    sms_consent_attested: bool = False
