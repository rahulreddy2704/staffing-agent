"""JobDiva ATS adapter."""

from datetime import datetime
from typing import Any

from app.modules.ats.adapters.base import AdapterConfig, PullResult


class JobDivaConfig(AdapterConfig):
    """JobDiva API config."""

    base_url: str | None = None


class JobDiva:
    """JobDiva ATS integration."""

    LABEL = "JobDiva"
    SECRET_LABEL = "API Token"
    CONFIG = JobDivaConfig

    def __init__(self, config: dict[str, Any], secret: str | None = None) -> None:
        self.config = JobDivaConfig(**config) if config else JobDivaConfig()
        self.secret = secret

    def pull_candidates(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        """Pull candidates from JobDiva."""
        raise NotImplementedError("Live JobDiva integration is not implemented")

    def pull_jobs(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        """Pull jobs from JobDiva."""
        raise NotImplementedError("Live JobDiva integration is not implemented")

    def push_submittal(self, external_id: str, data: dict[str, Any]) -> bool:
        raise NotImplementedError("Live JobDiva integration is not implemented")

    def push_activity(self, external_id: str, data: dict[str, Any]) -> bool:
        raise NotImplementedError("Live JobDiva integration is not implemented")

    def push_note(self, external_id: str, data: dict[str, Any]) -> bool:
        raise NotImplementedError("Live JobDiva integration is not implemented")

    def health_check(self) -> tuple[bool, str]:
        if not self.secret:
            return False, "No API token configured"
        return False, "Live provider integration is not implemented"

    @property
    def capabilities(self) -> dict[str, bool]:
        return {
            "pull_candidates": False,
            "pull_jobs": False,
            "push_submittal": False,
            "push_activity": False,
            "push_note": False,
        }
