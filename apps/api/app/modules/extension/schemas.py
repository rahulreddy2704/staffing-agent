import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.modules.jobs.models import ApplyMethod
from app.modules.submissions.models import ResumeKind, SubmissionStatus
from app.modules.submissions.schemas import one_line

Label = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(one_line),
]


class ExtensionTokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Label = "Chrome extension"


class ExtensionTokenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    token_prefix: str
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None


class ExtensionTokenCreatedOut(ExtensionTokenOut):
    # Shown once: only its hash is stored.
    token: str


class ExtensionTokenListOut(BaseModel):
    items: list[ExtensionTokenOut]


class ExtensionUserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str


class ExtensionAgencyOut(BaseModel):
    id: uuid.UUID
    name: str


class ExtensionMeOut(BaseModel):
    user: ExtensionUserOut
    agency: ExtensionAgencyOut


class FillCandidateOut(BaseModel):
    """What the extension may type into an application form: the consultant's own details."""

    id: uuid.UUID
    full_name: str
    first_name: str
    last_name: str
    email: str | None
    phone: str | None
    city: str | None
    state: str | None
    country: str | None
    linkedin_url: str | None
    title: str | None
    years_experience: Decimal | None
    work_authorization: str | None
    # Null when the visa doesn't settle it; the recruiter answers those questions.
    requires_sponsorship: bool | None
    availability: str | None


class FillJobOut(BaseModel):
    id: uuid.UUID
    title: str | None


class FillRateOut(BaseModel):
    amount: Decimal
    unit: str


class FillResumeOut(BaseModel):
    filename: str
    content_type: str
    kind: ResumeKind


class PreparedSubmissionOut(BaseModel):
    id: uuid.UUID
    status: SubmissionStatus
    method: ApplyMethod
    posting_url: str | None
    # The page the extension is on is this submission's posting.
    matches_page: bool
    job: FillJobOut
    end_client: str | None
    candidate: FillCandidateOut
    rate: FillRateOut | None
    resume: FillResumeOut | None


class PreparedListOut(BaseModel):
    items: list[PreparedSubmissionOut]


class AppliedOut(BaseModel):
    id: uuid.UUID
    status: SubmissionStatus
    applied_at: datetime | None
