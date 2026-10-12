import pytest

from app.modules.integrations.email_sender import EmailMessage
from app.modules.scheduling import connections
from app.modules.scheduling.connections import Resolved
from tests.modules.outreach.conftest import clock, sent, sms_webhook  # noqa: F401
from tests.modules.outreach.helpers import Clock
from tests.modules.scheduling.helpers import FakeCalendar
from tests.modules.submissions.helpers import FakeSmtp
from tests.support import signup


@pytest.fixture(autouse=True)
def scheduling_clock(monkeypatch: pytest.MonkeyPatch, clock: Clock) -> Clock:  # noqa: F811
    """Scheduling time follows outreach's fixed clock (17:00 UTC today), so tests can move it
    to see reminders fire."""
    monkeypatch.setattr("app.modules.scheduling.clock.now", lambda: clock.now)
    return clock


@pytest.fixture(autouse=True)
def smtp(monkeypatch: pytest.MonkeyPatch) -> FakeSmtp:
    """No test reaches a real mail server (recruiter mailboxes)."""
    fake = FakeSmtp()
    monkeypatch.setattr("app.modules.integrations.smtp_sender.get_smtp_transport", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def mail(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Captures the invites and reminders the platform emails to recruiters and clients."""
    box: list[EmailMessage] = []

    class Recorder:
        def send(self, message: EmailMessage) -> str:
            box.append(message)
            return f"mail-{len(box)}"

    monkeypatch.setattr(
        "app.modules.scheduling.providers.ics_email.get_email_sender", lambda: Recorder()
    )
    return box


@pytest.fixture
def calendar(monkeypatch: pytest.MonkeyPatch) -> FakeCalendar:
    """A recruiter's calendar that records events, in place of the built-in .ics provider."""
    fake = FakeCalendar()
    monkeypatch.setattr(
        connections, "resolve", lambda db, user_id, prefer=None: Resolved(fake, fake.name)
    )
    return fake


@pytest.fixture
def owner(client):
    return signup(client)
