"""Test ATS adapters."""

import pytest

from app.modules.ats.adapters import build_adapter, catalog
from app.modules.ats.adapters.fakes import FakeBullhorn, FakeCeipal, FakeJobDiva
from app.modules.ats.models import ATSProvider


def test_fake_bullhorn_pull_candidates():
    """Test FakeBullhorn returns candidates."""
    adapter = FakeBullhorn({})
    result = adapter.pull_candidates(None, {})
    assert len(result.candidates) == 2
    assert result.candidates[0].external_id == "candidate_1"
    assert result.candidates[0].fields["name"] == "Alice"


def test_fake_bullhorn_health_check():
    """Test Bullhorn health check."""
    adapter = FakeBullhorn({}, secret=None)
    ok, msg = adapter.health_check()
    assert not ok
    assert "No credentials" in msg

    adapter = FakeBullhorn({}, secret="token123")
    ok, msg = adapter.health_check()
    assert ok
    assert "Connected" in msg


def test_fake_ceipal_health_check():
    """Test Ceipal health check."""
    adapter = FakeCeipal({}, secret=None)
    ok, msg = adapter.health_check()
    assert not ok


def test_fake_jobdiva_health_check():
    """Test JobDiva health check."""
    adapter = FakeJobDiva({}, secret=None)
    ok, msg = adapter.health_check()
    assert not ok


def test_build_adapter_bullhorn():
    """Test adapter factory builds Bullhorn."""
    adapter = build_adapter(ATSProvider.BULLHORN, {}, None)
    assert isinstance(adapter, FakeBullhorn)


def test_build_adapter_with_secret():
    """Test adapter factory with encrypted secret."""
    from app.core.secrets import encrypt_secret

    secret = encrypt_secret("test-token")
    adapter = build_adapter(ATSProvider.BULLHORN, {}, secret)
    assert isinstance(adapter, FakeBullhorn)
    ok, msg = adapter.health_check()
    assert ok


def test_catalog():
    """Test adapter catalog."""
    providers = catalog()
    assert len(providers) == 3
    labels = {p["provider"] for p in providers}
    assert labels == {"bullhorn", "ceipal", "jobdiva"}
