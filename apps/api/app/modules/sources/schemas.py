import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from app.modules.sources.models import AdapterKind, Provider, RunStatus, RunTrigger

SourceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Schedule = Annotated[int, Field(ge=15, le=1440, description="Minutes between runs")]
MAX_SECRET = 2000


def _check_secret(value: SecretStr | None) -> SecretStr | None:
    if value is None:
        return None
    plain = value.get_secret_value().strip()
    if not plain or len(plain) > MAX_SECRET:
        raise ValueError(f"must be 1 to {MAX_SECRET} characters")
    return SecretStr(plain)


class SourceCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: SourceName
    adapter: AdapterKind
    provider: Provider
    config: dict[str, Any] = Field(default_factory=dict)
    # The password or API key. Stored encrypted; never returned.
    secret: SecretStr | None = None
    schedule_minutes: Schedule = 120
    enabled: bool = True

    _secret = field_validator("secret")(_check_secret)


class SourceUpdateIn(BaseModel):
    """Only fields sent are changed. `config` replaces the whole settings object."""

    model_config = ConfigDict(extra="forbid")

    name: SourceName | None = None
    config: dict[str, Any] | None = None
    secret: SecretStr | None = None
    schedule_minutes: Schedule | None = None
    enabled: bool | None = None

    _secret = field_validator("secret")(_check_secret)


class SourceRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    trigger: RunTrigger
    status: RunStatus
    started_at: datetime
    finished_at: datetime
    fetched_count: int
    created_count: int
    duplicate_count: int
    skipped_count: int
    error: str | None
    details: dict[str, Any]


class SourceRunListOut(BaseModel):
    items: list[SourceRunOut]


class SourceOut(BaseModel):
    id: uuid.UUID
    name: str
    adapter: AdapterKind
    provider: Provider
    config: dict[str, Any]
    has_secret: bool
    schedule_minutes: int
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_success_at: datetime | None
    last_status: RunStatus | None
    last_error: str | None
    consecutive_failures: int
    created_at: datetime
    posting_count: int
    last_run: SourceRunOut | None


class SourceListOut(BaseModel):
    items: list[SourceOut]


class GateSourceOut(BaseModel):
    """One source's intake gate over the last `days` days: what it saw, passed, and blocked."""

    source_id: uuid.UUID
    source_name: str
    days: int
    evaluated: int
    passed: int
    rejected: dict[str, int]  # reason code -> postings (observe mode: would-be-blocked)


class PullSummaryOut(BaseModel):
    """The strip above the source list: how the feeds are doing right now."""

    running: int  # enabled and the last run succeeded (or hasn't run yet)
    failing: int  # enabled and the last run failed
    paused: int  # turned off
    last_pull_at: datetime | None
    next_pull_at: datetime | None
    new_this_hour: int  # postings fetched in the last hour
    gate_mode: str  # observe (blocks nothing) or enforce, for this agency
    gate: list[GateSourceOut] = []  # the reason breakdown, last 14 days, per source
    bench_empty: bool = False  # no marketed consultant: postings are held, not dropped


class SourceTestOut(BaseModel):
    ok: bool
    message: str


class RunQueuedOut(BaseModel):
    queued: bool


class CatalogFieldOut(BaseModel):
    name: str
    label: str
    kind: Literal["text", "number", "boolean", "list"]
    required: bool
    default: Any = None
    help: str | None = None
    minimum: int | None = None
    maximum: int | None = None


class CatalogAdapterOut(BaseModel):
    adapter: AdapterKind
    provider: Provider
    label: str
    secret_label: str
    fields: list[CatalogFieldOut]


class CatalogOut(BaseModel):
    adapters: list[CatalogAdapterOut]


class RawPostingItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID
    title: str | None
    company: str | None
    location_text: str | None
    url: str | None
    posted_at: datetime | None
    fetched_at: datetime
    last_seen_at: datetime
    sender_email: str | None
    sender_name: str | None


class RawPostingOut(RawPostingItem):
    external_id: str
    source_message_id: str | None
    body: str
    raw: dict[str, Any]


class RawPostingListOut(BaseModel):
    items: list[RawPostingItem]
    total: int
