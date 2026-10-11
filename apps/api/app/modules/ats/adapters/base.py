"""ATSAdapter interface for syncing with ATS providers."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict


class ATSConfigError(Exception):
    """Adapter config is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class AdapterConfig(BaseModel):
    """Base for adapter settings (never credentials)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


@dataclass(frozen=True, slots=True)
class ATSRecord:
    """An entity pulled from the ATS."""

    external_id: str
    fields: dict[str, Any]
    modified_at: datetime | None = None


@dataclass
class PullResult:
    """Pull operation result."""

    candidates: list[ATSRecord] = None
    jobs: list[ATSRecord] = None
    next_cursor: dict[str, Any] = None
    error: str | None = None

    def __post_init__(self) -> None:
        if self.candidates is None:
            self.candidates = []
        if self.jobs is None:
            self.jobs = []
        if self.next_cursor is None:
            self.next_cursor = {}


class ATSAdapter(Protocol):
    """Interface all ATS adapters implement."""

    LABEL: ClassVar[str]
    SECRET_LABEL: ClassVar[str]
    CONFIG: ClassVar[type[AdapterConfig]]

    def pull_candidates(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult: ...

    def pull_jobs(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult: ...

    def push_submittal(self, external_id: str, data: dict[str, Any]) -> bool: ...

    def push_activity(self, external_id: str, data: dict[str, Any]) -> bool: ...

    def push_note(self, external_id: str, data: dict[str, Any]) -> bool: ...

    def health_check(self) -> tuple[bool, str]: ...

    @property
    def capabilities(self) -> dict[str, bool]: ...
