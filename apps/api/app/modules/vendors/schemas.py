import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.modules.requirements.extract import FREE_MAIL_DOMAINS

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
_DOMAIN = re.compile(r"^(?=.{3,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9-]+)+$")


class VendorContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    email: EmailStr | None = None

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str | None) -> str | None:
        return value.lower() if value else None


class VendorRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: str
    domain: str | None
    tier: int | None


class VendorOut(VendorRef):
    contacts: list[VendorContact]
    response_rate: Decimal | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    requirement_count: int = 0


class VendorListOut(BaseModel):
    items: list[VendorOut]
    total: int


class VendorUpdateIn(BaseModel):
    """A recruiter's corrections. Only fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    company: Name | None = None
    domain: Annotated[str, StringConstraints(strip_whitespace=True, max_length=253)] | None = None
    contacts: list[VendorContact] | None = Field(default=None, max_length=20)
    tier: Annotated[int, Field(ge=1, le=3)] | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None = None

    @field_validator("domain")
    @classmethod
    def _domain(cls, value: str | None) -> str | None:
        if not value:
            return None
        domain = value.lower().removeprefix("www.")
        if not _DOMAIN.match(domain):
            raise ValueError("not a domain name, e.g. nimbusly.com")
        if domain in FREE_MAIL_DOMAINS:
            raise ValueError("a free email domain can't identify a vendor")
        return domain
