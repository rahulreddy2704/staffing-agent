"""ATS API schemas."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.modules.ats.models import ATSConnectionStatus, ATSProvider


class ATSConnectionCreateIn(BaseModel):
    provider: ATSProvider
    config: dict[str, Any] = Field(default_factory=dict)
    secret: str | None = None


class ATSConnectionUpdateIn(BaseModel):
    config: dict[str, Any] | None = None
    secret: str | None = None


class ATSConnectionOut(BaseModel):
    id: uuid.UUID
    provider: ATSProvider
    config: dict[str, Any]
    status: ATSConnectionStatus
    last_run_at: datetime | None
    last_error: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ATSRunOut(BaseModel):
    id: uuid.UUID
    connection_id: uuid.UUID
    started_at: datetime
    finished_at: datetime
    pulled_count: int
    pushed_count: int
    error_count: int
    error_log: dict[str, Any]

    model_config = {"from_attributes": True}


class ATSConnectionListOut(BaseModel):
    items: list[ATSConnectionOut]


class ATSRunListOut(BaseModel):
    items: list[ATSRunOut]


class ATSHealthCheckOut(BaseModel):
    ok: bool
    message: str
