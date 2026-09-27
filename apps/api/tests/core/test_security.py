import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    JWT_ALGORITHM,
    InvalidAccessToken,
    create_access_token,
    decode_access_token,
    derive_url_token,
    hash_password,
    hash_url_token,
    new_token_nonce,
    verify_password,
)


def test_password_hash_round_trip():
    hashed = hash_password("a long enough password")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "a long enough password")
    assert not verify_password(hashed, "a different password")
    assert not verify_password("not-a-hash", "a long enough password")


def test_access_token_round_trip():
    user_id, agency_id = uuid.uuid4(), uuid.uuid4()
    token, expires_at = create_access_token(user_id, agency_id)
    claims = decode_access_token(token)
    assert (claims.user_id, claims.agency_id) == (user_id, agency_id)
    assert abs((claims.expires_at - expires_at).total_seconds()) < 1


def test_expired_token_is_rejected():
    token, _ = create_access_token(
        uuid.uuid4(), uuid.uuid4(), now=datetime.now(UTC) - timedelta(days=2)
    )
    with pytest.raises(InvalidAccessToken):
        decode_access_token(token)


def test_tampered_or_foreign_tokens_are_rejected():
    token, _ = create_access_token(uuid.uuid4(), uuid.uuid4())
    header, payload, signature = token.split(".")
    tampered = ".".join(
        [header, payload, signature[:-2] + ("A" if signature[-2] != "A" else "B") + signature[-1]]
    )
    now = datetime.now(UTC)
    base = {"sub": str(uuid.uuid4()), "agency_id": str(uuid.uuid4()), "iss": "staffpilot"}
    base |= {"iat": now, "exp": now + timedelta(hours=1)}
    secret = get_settings().secret_key.get_secret_value()
    wrong_key = jwt.encode(
        base | {"typ": "access"}, "another-secret-key-with-32-characters!", JWT_ALGORITHM
    )
    wrong_type = jwt.encode(base | {"typ": "refresh"}, secret, JWT_ALGORITHM)
    unsigned = jwt.encode(base | {"typ": "access"}, None, "none")
    for bad in (tampered, wrong_key, wrong_type, unsigned, "not-a-jwt"):
        with pytest.raises(InvalidAccessToken):
            decode_access_token(bad)


def test_url_tokens_are_derived_from_the_secret_and_rotate_with_the_nonce(configure):
    row_id, nonce = str(uuid.uuid4()), new_token_nonce()
    token = derive_url_token("invite", row_id, nonce)
    assert token == derive_url_token("invite", row_id, nonce)  # recomputable by the worker
    assert len(token) >= 40 and "=" not in token and "/" not in token  # URL-path safe
    assert token != derive_url_token("invite", row_id, new_token_nonce())
    assert token != derive_url_token("screening", row_id, nonce)
    assert len(hash_url_token(token)) == 64
    configure(secret_key="a-completely-different-secret-key-for-this-test")
    assert token != derive_url_token("invite", row_id, nonce)
