import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.modules.candidates import normalize

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ContactIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    email: EmailStr | None = None
    phone: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = None
    title: Short | None = None

    @field_validator("email")
    @classmethod
    def _lower(cls, value: str | None) -> str | None:
        return value.lower() if value else None

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if not value:
            return None
        phone = normalize.normalize_phone(value)
        if phone is None:
            raise ValueError("not a valid phone number")
        return phone


class ClientCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    website: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    contacts: list[ContactIn] = Field(default_factory=list, max_length=50)
    notes: Annotated[str, StringConstraints(max_length=5000)] | None = None


class ClientUpdateIn(BaseModel):
    """Only the fields sent are changed."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    website: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None
    contacts: list[ContactIn] | None = Field(default=None, max_length=50)
    notes: Annotated[str, StringConstraints(max_length=5000)] | None = None


class ContactOut(BaseModel):
    name: str
    email: str | None = None
    phone: str | None = None
    title: str | None = None


class ClientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    website: str | None
    contacts: list[ContactOut]
    notes: str | None
    created_at: datetime
    updated_at: datetime


class ClientRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class ClientListOut(BaseModel):
    items: list[ClientOut]
