"""Encryption for credentials agencies store in the app (source passwords, provider API keys).

Values are encrypted with Fernet (AES-128-CBC with an HMAC) under a key derived from
SECRETS_ENCRYPTION_KEY, or from SECRET_KEY in development. Plain values never leave the
service layer: API responses only say whether a secret is set.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

_CONTEXT = b"staffpilot-secrets-v1:"


class SecretUnreadableError(Exception):
    """The value was encrypted under another key (SECRETS_ENCRYPTION_KEY changed)."""


def _fernet() -> Fernet:
    settings = get_settings()
    configured = settings.secrets_encryption_key or settings.secret_key
    digest = hashlib.sha256(_CONTEXT + configured.get_secret_value().encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> bytes:
    return _fernet().encrypt(value.encode())


def decrypt_secret(token: bytes) -> str:
    try:
        return _fernet().decrypt(token).decode()
    except InvalidToken:
        raise SecretUnreadableError(
            "The saved credential can't be read (the encryption key changed). Enter it again."
        ) from None
