import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.confirmations.models import Answer

ITEM_KEYS = ("location", "work_type", "pay_rate", "availability")
ItemKey = Literal["location", "work_type", "pay_rate", "availability"]


class ChecklistItem(BaseModel):
    key: ItemKey
    label: str
    answer: Answer | None


class AnswersIn(BaseModel):
    """Only the points sent are changed. A null clears one answer."""

    model_config = {"extra": "forbid"}

    location: Answer | None = None
    work_type: Answer | None = None
    pay_rate: Answer | None = None
    availability: Answer | None = None
    notes: str | None = Field(default=None, max_length=1000)


class ConfirmationOut(BaseModel):
    """The recruiter's sheet for one consultant on one requirement."""

    id: uuid.UUID
    job_id: uuid.UUID
    candidate_id: uuid.UUID
    candidate_name: str
    link_url: str
    items: list[ChecklistItem]
    notes: str | None
    ready: bool
    sent_at: datetime | None
    answered_at: datetime | None


class ConfirmationListOut(BaseModel):
    items: list[ConfirmationOut]


class ConfirmIn(BaseModel):
    model_config = {"extra": "forbid"}

    candidate_id: uuid.UUID


class PublicConfirmationOut(BaseModel):
    """What the consultant sees on their phone. No contact details, no vendor name."""

    agency_name: str
    role_title: str
    items: list[ChecklistItem]
    answered: int
    total: int
