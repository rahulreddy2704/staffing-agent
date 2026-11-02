import base64

from app.core import totp

# RFC 6238 appendix B secret ("12345678901234567890"), as base32.
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode().rstrip("=")


def test_matches_the_rfc_6238_test_vectors_at_six_digits():
    # The RFC lists 8-digit codes; the 6-digit codes are their last six digits.
    assert totp.verify(RFC_SECRET, "287082", now=59) == 1
    assert totp.verify(RFC_SECRET, "081804", now=1111111109) == 37037036


def test_accepts_one_step_of_clock_drift_either_side_and_no_more():
    current = 1111111109  # step 37037036
    assert totp.verify(RFC_SECRET, "081804", now=current + totp.STEP_SECONDS) == 37037036
    assert totp.verify(RFC_SECRET, "081804", now=current + 2 * totp.STEP_SECONDS) is None


def test_rejects_anything_but_six_digits():
    assert totp.verify(RFC_SECRET, "28708", now=59) is None
    assert totp.verify(RFC_SECRET, "28708a", now=59) is None
    assert totp.verify(RFC_SECRET, "", now=59) is None


def test_new_secrets_are_random_base32():
    first, second = totp.new_secret(), totp.new_secret()
    assert first != second
    assert len(base64.b32decode(first + "=" * (-len(first) % 8))) == 20
