import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.modules.candidates.models import RateUnit, TaxTerm, WorkAuthorization
from app.modules.jobs.models import (
    ApplyMethod,
    EmploymentType,
    JobSource,
    JobStatus,
    ParseStatus,
    RemoteType,
)
from app.modules.jobs.schemas import MAX_JOB_TEXT
from app.modules.sources.models import AdapterKind
from app.modules.vendors.schemas import VendorRef

Url = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise ValueError("include a time zone offset")
    return value


def _http(value: str | None) -> str | None:
    if not value:
        return None
    if not value.lower().startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return value


class RequirementPasteIn(BaseModel):
    """A vendor's requirement pasted by a recruiter (an email body or a board posting)."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=30, max_length=MAX_JOB_TEXT)
    ]
    posting_url: Url | None = None
    posted_at: datetime | None = None

    @field_validator("posted_at")
    @classmethod
    def _posted(cls, value: datetime | None) -> datetime | None:
        return _aware(value)

    @field_validator("posting_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return _http(value)


class RequirementUpdateIn(BaseModel):
    """A recruiter's corrections. Only fields sent are changed, and each is then kept
    through later reclassification."""

    model_config = ConfigDict(extra="forbid")

    c2c_allowed: bool | None = None
    tax_terms: list[TaxTerm] | None = Field(default=None, max_length=3)
    work_auth_allowed: list[WorkAuthorization] | None = Field(default=None, max_length=11)
    work_auth_blocked: list[WorkAuthorization] | None = Field(default=None, max_length=11)
    third_party_ok: bool | None = None
    end_client: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = (
        None
    )
    vendor_contact_email: EmailStr | None = None
    vendor_contact_name: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None
    ) = None
    apply_method: ApplyMethod | None = None
    posting_url: Url | None = None
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def _expires(cls, value: datetime | None) -> datetime | None:
        return _aware(value)

    @field_validator("posting_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return _http(value)

    @field_validator("end_client", "vendor_contact_name")
    @classmethod
    def _blank(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("vendor_contact_email")
    @classmethod
    def _lower(cls, value: str | None) -> str | None:
        return value.lower() if value else None


class SourceRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    adapter: AdapterKind


class RequirementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str | None
    status: JobStatus
    source: JobSource
    parse_status: ParseStatus | None
    city: str | None
    state: str | None
    remote_type: RemoteType | None
    employment_type: EmploymentType | None
    duration_text: str | None
    must_have_skills: list[str]
    bill_rate: Decimal | None
    pay_rate_min: Decimal | None
    pay_rate_max: Decimal | None
    rate_unit: RateUnit | None
    c2c_allowed: bool | None
    c2c_confidence: Decimal | None
    tax_terms: list[TaxTerm]
    work_auth_allowed: list[WorkAuthorization]
    work_auth_blocked: list[WorkAuthorization]
    third_party_ok: bool | None
    end_client: str | None
    vendor: VendorRef | None
    # The BS1 source it was fetched from (null for pastes).
    origin: SourceRef | None
    vendor_contact_email: str | None
    vendor_contact_name: str | None
    apply_method: ApplyMethod | None
    posting_url: str | None
    posted_at: datetime | None
    received_at: datetime
    expires_at: datetime | None
    dedupe_group_id: uuid.UUID | None


class RequirementGroupOut(BaseModel):
    group_id: uuid.UUID
    # Members that match the filters, newest first. The first one stands for the role.
    items: list[RequirementOut]


class RequirementFeedOut(BaseModel):
    groups: list[RequirementGroupOut]
    total: int  # roles (groups), not postings


class RequirementDetailOut(RequirementOut):
    nice_to_have_skills: list[str]
    min_years_experience: Decimal | None
    interview_process: str | None
    description_raw: str | None
    parse_error: str | None
    external_id: str | None
    classification: dict[str, Any]
    edited_fields: list[str]
    # Whether it is still in the feed (open status and not expired).
    is_open: bool = True
    # The same role from other vendors.
    also_posted_by: list[RequirementOut] = []


class GateSettingsIn(BaseModel):
    """A partial update of the BS8 gate settings (owner or admin)."""

    mode: Literal["observe", "enforce"] | None = None
    max_age_hours: int | None = Field(default=None, ge=1, le=336)
    skill_overlap_pct: int | None = Field(default=None, ge=0, le=100)
    hold_on_empty_bench: bool | None = None
