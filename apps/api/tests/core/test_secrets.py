import pytest

from app.core.secrets import SecretUnreadableError, decrypt_secret, encrypt_secret


def test_secrets_round_trip_and_are_not_stored_in_the_clear():
    token = encrypt_secret("app-password-123")
    assert b"app-password-123" not in token
    assert decrypt_secret(token) == "app-password-123"
    assert encrypt_secret("app-password-123") != token  # a fresh IV every time


def test_a_changed_key_makes_old_secrets_unreadable(configure):
    token = encrypt_secret("app-password-123")
    configure(SECRETS_ENCRYPTION_KEY="another-key-" + "x" * 30)
    with pytest.raises(SecretUnreadableError, match="Enter it again"):
        decrypt_secret(token)


def test_the_encryption_key_is_used_instead_of_the_session_key(configure):
    configure(SECRETS_ENCRYPTION_KEY="k" * 40)
    token = encrypt_secret("value")
    configure(SECRETS_ENCRYPTION_KEY="k" * 40, SECRET_KEY="s" * 40)
    assert decrypt_secret(token) == "value"
