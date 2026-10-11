"""Test ATS service."""

import uuid

import pytest
from sqlalchemy import select

from app.core.secrets import encrypt_secret
from app.modules.ats.adapters import build_adapter
from app.modules.ats.models import ATSProvider


def test_build_adapter_decrypt_secret_error(monkeypatch):
    """Test adapter factory handles decryption errors gracefully."""
    from app.modules.ats.adapters import ATSConfigError

    # Create an invalid secret token
    invalid_secret = b"not-a-valid-fernet-token"

    with pytest.raises(ATSConfigError, match="can't be decrypted"):
        build_adapter(ATSProvider.BULLHORN, {}, invalid_secret)
