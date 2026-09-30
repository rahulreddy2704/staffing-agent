from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.auth.schemas import Email, PersonName
from app.modules.mailboxes.models import MailboxSecurity

Host = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.-]+$"
    ),
]


class MailboxIn(BaseModel):
    """The recruiter's outgoing mail settings. `password` may be left out to keep the saved one
    (only when the host and username don't change)."""

    model_config = ConfigDict(extra="forbid")

    from_name: PersonName | None = None
    from_email: Email
    smtp_host: Host
    smtp_port: Annotated[int, Field(ge=1, le=65535)]
    security: MailboxSecurity
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=500)] | None = None


class MailboxOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_name: str | None
    from_email: str
    smtp_host: str
    smtp_port: int
    security: MailboxSecurity
    username: str
    # The password is never returned; this only says one is saved.
    has_password: bool = True
    verified_at: datetime | None
    last_error: str | None
    last_used_at: datetime | None
    updated_at: datetime


class MailboxStatusOut(BaseModel):
    mailbox: MailboxOut | None
