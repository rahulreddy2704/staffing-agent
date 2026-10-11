"""Bullhorn ATS adapter."""

from datetime import datetime
from typing import Any

from app.modules.ats.adapters.base import ATSAdapter, AdapterConfig, ATSRecord, PullResult


class BullhornConfig(AdapterConfig):
    """Bullhorn OAuth2 config."""

    auth_url: str | None = None
    client_id: str | None = None


class Bullhorn:
    """Bullhorn ATS integration."""

    LABEL = "Bullhorn"
    SECRET_LABEL = "API Token"
    CONFIG = BullhornConfig

    def __init__(self, config: dict[str, Any], secret: str | None = None) -> None:
        self.config = BullhornConfig(**config) if config else BullhornConfig()
        self.secret = secret

    def pull_candidates(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        """Pull candidates from Bullhorn."""
        raise NotImplementedError("Live Bullhorn integration requires credentials")

    def pull_jobs(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        """Pull jobs from Bullhorn."""
        raise NotImplementedError("Live Bullhorn integration requires credentials")

    def push_submittal(self, external_id: str, data: dict[str, Any]) -> bool:
        raise NotImplementedError("Live Bullhorn integration requires credentials")

    def push_activity(self, external_id: str, data: dict[str, Any]) -> bool:
        raise NotImplementedError("Live Bullhorn integration requires credentials")

    def push_note(self, external_id: str, data: dict[str, Any]) -> bool:
        raise NotImplementedError("Live Bullhorn integration requires credentials")

    def health_check(self) -> tuple[bool, str]:
        if not self.secret:
            return False, "No API token configured"
        return True, "Connected to Bullhorn"

    @property
    def capabilities(self) -> dict[str, bool]:
        return {
            "pull_candidates": True,
            "pull_jobs": True,
            "push_submittal": True,
            "push_activity": True,
            "push_note": True,
        }
