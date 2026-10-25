import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.vendor_contacts.models import VendorContactStatus

Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)]


class Template(BaseModel):
    subject: str
    body: str


class VendorContactOut(BaseModel):
    """The vendor step for one requirement. `apply_unlocked` is what the Apply button reads."""

    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    status: VendorContactStatus
    vendor_name: str | None
    vendor_email: str | None
    template: Template
    sent_subject: str | None
    sent_body: str | None
    emailed_at: datetime | None
    reply_note: str | None
    replied_at: datetime | None
    confirmed_at: datetime | None
    apply_unlocked: bool


class EmailedIn(BaseModel):
    """The message as the recruiter sent it from their own mailbox."""

    model_config = {"extra": "forbid"}

    subject: Subject
    body: Body


class RepliedIn(BaseModel):
    model_config = {"extra": "forbid"}

    note: str | None = Field(default=None, max_length=1000)
