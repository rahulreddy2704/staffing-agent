import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.candidates.models import RateUnit
from app.modules.outreach.models import Channel, MessageStatus
from app.modules.reactivation.models import CampaignStatus, Response


class CampaignIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    months: int = Field(default=6, ge=1, le=60)
    job_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    channel_mode: Literal["auto", "sms", "email"] = "auto"
    batch_size: int = Field(default=20, ge=1, le=50)


class CampaignOut(CampaignIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: CampaignStatus
    created_at: datetime


class FitJob(BaseModel):
    job_id: uuid.UUID
    title: str
    score: int


class PreviewItem(BaseModel):
    candidate_id: uuid.UUID
    full_name: str
    channel: Channel
    fit_jobs: list[FitJob]
    subject: str | None
    body: str
    send_after: datetime | None


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


class RecipientOut(BaseModel):
    candidate_id: uuid.UUID
    full_name: str
    channel: Channel
    status: MessageStatus
    response: Response | None
    responded_at: datetime | None
    fit_jobs: list[FitJob]


class CampaignDetail(CampaignOut):
    recipients: list[RecipientOut]
    placements: int


class AvailabilityIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    response: Response
    availability: str | None = Field(default=None, min_length=1, max_length=200)
    rate_expectation: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    rate_unit: RateUnit | None = None

    @model_validator(mode="after")
    def rate_has_unit(self) -> "AvailabilityIn":
        if (self.rate_expectation is None) != (self.rate_unit is None):
            raise ValueError("A rate and its unit must be supplied together.")
        if self.response is not Response.OPEN and (
            self.availability is not None or self.rate_expectation is not None
        ):
            raise ValueError("Profile updates require an open-to-roles response.")
        return self


class AvailabilityOut(BaseModel):
    agency_name: str
    expires_at: datetime
    response: Response | None
    expired: bool
