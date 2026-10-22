"""Fake adapters for testing."""

from datetime import datetime
from typing import Any

from app.modules.ats.adapters.base import (
    AdapterConfig,
    ATSRecord,
    PullResult,
)


class FakeBullhornConfig(AdapterConfig):
    pass


class FakeBullhorn:
    """Fake Bullhorn adapter for testing."""

    LABEL = "Bullhorn (Test)"
    SECRET_LABEL = "Client ID & Secret"
    CONFIG = FakeBullhornConfig

    def __init__(self, config: dict[str, Any], secret: str | None = None) -> None:
        self.config = config
        self.secret = secret

    def pull_candidates(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        """Return two test candidates."""
        return PullResult(
            candidates=[
                ATSRecord(
                    external_id="candidate_1",
                    fields={
                        "full_name": "Alice",
                        "emails": ["alice@example.com"],
                        "skills": ["Python"],
                    },
                    modified_at=datetime.now(),
                ),
                ATSRecord(
                    external_id="candidate_2",
                    fields={"full_name": "Bob", "emails": ["bob@example.com"], "skills": ["Java"]},
                    modified_at=datetime.now(),
                ),
            ],
        )

    def pull_jobs(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        """Return one test job."""
        return PullResult(
            jobs=[
                ATSRecord(
                    external_id="job_1",
                    fields={"title": "Python Developer", "remote_type": "remote"},
                    modified_at=datetime.now(),
                ),
            ],
        )

    def push_submittal(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def push_activity(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def push_note(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def health_check(self) -> tuple[bool, str]:
        if not self.secret:
            return False, "No credentials configured"
        return True, "Connected"

    @property
    def capabilities(self) -> dict[str, bool]:
        return {"pull_candidates": True, "pull_jobs": True, "push": True}


class FakeCeipalConfig(AdapterConfig):
    pass


class FakeCeipal:
    """Fake Ceipal adapter for testing."""

    LABEL = "Ceipal (Test)"
    SECRET_LABEL = "Email & Password"
    CONFIG = FakeCeipalConfig

    def __init__(self, config: dict[str, Any], secret: str | None = None) -> None:
        self.config = config
        self.secret = secret

    def pull_candidates(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        return PullResult(candidates=[])

    def pull_jobs(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        return PullResult(jobs=[])

    def push_submittal(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def push_activity(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def push_note(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def health_check(self) -> tuple[bool, str]:
        if not self.secret:
            return False, "No credentials configured"
        return True, "Connected"

    @property
    def capabilities(self) -> dict[str, bool]:
        return {"pull_candidates": True, "pull_jobs": True, "push": True}


class FakeJobDivaConfig(AdapterConfig):
    pass


class FakeJobDiva:
    """Fake JobDiva adapter for testing."""

    LABEL = "JobDiva (Test)"
    SECRET_LABEL = "Client ID & Username"
    CONFIG = FakeJobDivaConfig

    def __init__(self, config: dict[str, Any], secret: str | None = None) -> None:
        self.config = config
        self.secret = secret

    def pull_candidates(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        return PullResult(candidates=[])

    def pull_jobs(self, since: datetime | None, cursor: dict[str, Any]) -> PullResult:
        return PullResult(jobs=[])

    def push_submittal(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def push_activity(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def push_note(self, external_id: str, data: dict[str, Any]) -> bool:
        return True

    def health_check(self) -> tuple[bool, str]:
        if not self.secret:
            return False, "No credentials configured"
        return True, "Connected"

    @property
    def capabilities(self) -> dict[str, bool]:
        return {"pull_candidates": True, "pull_jobs": True, "push": True}
