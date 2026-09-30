import pytest

from app.modules.submissions import prepared
from tests.modules.submissions.helpers import FakeSmtp
from tests.support import signup


@pytest.fixture(autouse=True)
def smtp(monkeypatch: pytest.MonkeyPatch) -> FakeSmtp:
    """No test reaches a real mail server."""
    fake = FakeSmtp()
    monkeypatch.setattr("app.modules.integrations.smtp_sender.get_smtp_transport", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def without_preparation(monkeypatch: pytest.MonkeyPatch) -> None:
    """BS5 on its own: no BS4 verification and no tailored resume, unless a test sets them."""
    monkeypatch.setattr(prepared, "readiness", lambda db, **_: None)
    monkeypatch.setattr(prepared, "_tailored_available", lambda: False)


@pytest.fixture
def owner(client):
    return signup(client)
