"""Test setup.

Tests run against a real Postgres database named `<dev database>_test`, dropped, recreated and
migrated once per run. The app connects as the restricted app role, so row-level security is
exercised exactly as in production. Every table is truncated before each test.
"""

import os
import shutil
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.modules.candidates import resumes

API_DIR = Path(__file__).resolve().parents[1]


def _test_database(url: str) -> str:
    parsed = make_url(url)
    name = parsed.database or "staffpilot"
    if not name.endswith("_test"):
        name = f"{name}_test"
    return parsed.set(database=name).render_as_string(hide_password=False)


# Point the app at the test database before anything creates an engine.
os.environ["ENVIRONMENT"] = "test"
_base = Settings()
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or _test_database(
    _base.database_url
)
os.environ["DATABASE_ADMIN_URL"] = os.environ.get("TEST_DATABASE_ADMIN_URL") or _test_database(
    _base.database_admin_url
)
# The developer's .env (and any real keys in the environment) only locate the database above.
# Every other setting is the default or set by a test, so a real key never reaches a test and
# "not configured" paths stay testable.
Settings.model_config["env_file"] = None
for _secret in (
    "ANTHROPIC_API_KEY",
    "VOYAGE_API_KEY",
    "SENDGRID_API_KEY",
    "INBOUND_WEBHOOK_SECRET",
    "S3_ACCESS_KEY_ID",
    "S3_SECRET_ACCESS_KEY",
    "LLM_MODEL",
    "LLM_RERANK_MODEL",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
    "SIGNUP_CODE",
    "SUPPORT_EMAIL",
    "AUTH_RATE_LIMIT_PER_MINUTE",
    "CLAMAV_HOST",
):
    os.environ.pop(_secret, None)
os.environ.update(
    {
        "EMAIL_BACKEND": "console",
        "CELERY_TASK_ALWAYS_EAGER": "true",
        "COOKIE_SECURE": "false",
        "WEB_APP_URL": "http://web.test",
        # Tests resend invites back to back; the cooldown has its own test.
        "INVITE_RESEND_COOLDOWN_SECONDS": "0",
        # Most tests exercise recruiting; the switch's own tests turn it off.
        "NEW_AGENCY_RECRUITMENT_ENABLED": "true",
        "ATS_USE_FAKES": "true",
        "STORAGE_BACKEND": "local",
        "STORAGE_LOCAL_DIR": tempfile.mkdtemp(prefix="staffpilot-test-storage-"),
    }
)
get_settings.cache_clear()
for _var in ("DATABASE_URL", "DATABASE_ADMIN_URL"):
    if not (make_url(os.environ[_var]).database or "").endswith("_test"):
        raise RuntimeError(f"{_var} must point at a *_test database; refusing to wipe it")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.db import Base, get_engine  # noqa: E402
from app.core.limits import api_limiter, auth_limiter  # noqa: E402
from app.main import create_app  # noqa: E402
from app.modules.integrations.email_sender import EmailMessage  # noqa: E402
from tests.fakes import FakeBillingProvider, FakeEmbedder, FakeLLM  # noqa: E402
from tests.support import ActivityGuard  # noqa: E402


@pytest.fixture(scope="session")
def admin_engine() -> Iterator[Engine]:
    engine = create_engine(os.environ["DATABASE_ADMIN_URL"], poolclass=NullPool)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _migrated_database() -> Iterator[None]:
    url = make_url(os.environ["DATABASE_ADMIN_URL"])
    server = create_engine(
        url.set(database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    with server.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    server.dispose()

    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["database_url"] = os.environ["DATABASE_ADMIN_URL"]
    config.attributes["skip_logging_config"] = True
    command.upgrade(config, "head")
    yield
    get_engine().dispose()
    shutil.rmtree(os.environ["STORAGE_LOCAL_DIR"], ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_database(admin_engine: Engine) -> None:
    tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
    with admin_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture(autouse=True)
def _fresh_rate_limits() -> None:
    """Every test client is "testclient"; the limits have their own test."""
    auth_limiter.reset()
    api_limiter.reset()


@pytest.fixture(autouse=True)
def activity_guard(request: pytest.FixtureRequest) -> Iterator[ActivityGuard]:
    """Fail any test whose commits write tenant rows without an activity row (rule 2)."""
    guard = ActivityGuard()
    guard.install()
    yield guard
    guard.uninstall()
    if guard.violations and request.node.get_closest_marker("allow_silent_writes") is None:
        pytest.fail(
            "Committed tenant writes without log_activity(): " + "; ".join(guard.violations)
        )


@pytest.fixture(autouse=True)
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[EmailMessage]:
    """Capture outgoing email instead of logging or sending it."""
    sent: list[EmailMessage] = []

    class _Recorder:
        def send(self, message: EmailMessage) -> None:
            sent.append(message)

    monkeypatch.setattr("app.modules.auth.tasks.get_email_sender", lambda: _Recorder())
    return sent


@pytest.fixture(autouse=True)
def llm(monkeypatch: pytest.MonkeyPatch) -> FakeLLM:
    """Replaces the LLM for parsing and match ranking. Tests set `llm.handler` to answer;
    without one, calls fail as if no API key were set."""
    fake = FakeLLM()
    for module in (
        "app.modules.candidates.parsing",
        "app.modules.jobs.parsing",
        "app.modules.matching.rerank",
        "app.modules.outreach.personalize",
        "app.modules.outreach.classify",
        "app.modules.prescreen.answers",
        "app.modules.prescreen.script",
        "app.modules.hotlists.rerank",
        "app.modules.submittals.writeup",
    ):
        monkeypatch.setattr(f"{module}.get_llm", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def embedder(monkeypatch: pytest.MonkeyPatch) -> FakeEmbedder:
    """Replaces the embeddings provider; records what would have been embedded."""
    fake = FakeEmbedder()
    for module in (
        "app.modules.candidates.embedding",
        "app.modules.matching.pipeline",
        "app.modules.hotlists.pipeline",
    ):
        monkeypatch.setattr(f"{module}.get_embedder", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def billing_provider(monkeypatch: pytest.MonkeyPatch) -> FakeBillingProvider:
    """Replaces the billing provider; records all calls for assertions."""
    fake = FakeBillingProvider()
    monkeypatch.setattr("app.modules.billing.service.get_billing_provider", lambda: fake)
    return fake


class _CleanScanner:
    def scan(self, data: bytes) -> None:
        return None


@pytest.fixture(autouse=True)
def scanner(monkeypatch: pytest.MonkeyPatch) -> None:
    """ENVIRONMENT is "test", so the real scanner refuses uploads without CLAMAV_HOST. Uploads
    in tests take a clean stub; tests of get_scanner itself call the real one."""
    monkeypatch.setattr(resumes, "get_scanner", lambda: _CleanScanner())


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture
def configure(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Settings]]:
    """Override settings for one test: configure(llm_model="...") -> fresh Settings."""

    def apply(**env: str) -> Settings:
        for key, value in env.items():
            monkeypatch.setenv(key.upper(), value)
        get_settings.cache_clear()
        return get_settings()

    yield apply
    get_settings.cache_clear()
