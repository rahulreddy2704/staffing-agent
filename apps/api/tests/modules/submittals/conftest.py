import pytest

from tests.modules.submissions.helpers import FakeSmtp
from tests.support import signup


@pytest.fixture(autouse=True)
def smtp(monkeypatch: pytest.MonkeyPatch) -> FakeSmtp:
    """No test reaches a real mail server."""
    fake = FakeSmtp()
    monkeypatch.setattr("app.modules.integrations.smtp_sender.get_smtp_transport", lambda: fake)
    return fake


@pytest.fixture
def owner(client):
    return signup(client)
