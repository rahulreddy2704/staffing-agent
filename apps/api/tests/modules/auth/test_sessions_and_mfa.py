import time

from app.core import totp
from app.modules.auth.mfa import INVALID_CODE, MFA_REQUIRED
from tests.support import API, PASSWORD, session_token, signup, unique_email

NEW_PASSWORD = "a-different-passphrase-2026"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def me(client, token: str):
    return client.get(f"{API}/auth/me", headers=bearer(token))


def login(client, email: str, password: str = PASSWORD, **extra):
    return client.post(f"{API}/auth/login", json={"email": email, "password": password, **extra})


def test_logout_ends_the_session_on_the_server(client):
    owner = signup(client)
    assert me(client, owner.token).status_code == 200

    client.post(f"{API}/auth/logout", cookies={"sp_session": owner.token})

    # A copy of the cookie taken before logout no longer works.
    assert me(client, owner.token).status_code == 401


def test_changing_the_password_ends_other_sessions_and_keeps_this_browser_in(client):
    owner = signup(client)
    other_device = session_token(login(client, owner.email))

    response = client.post(
        f"{API}/auth/change-password",
        headers=bearer(owner.token),
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 204
    assert me(client, owner.token).status_code == 401
    assert me(client, other_device).status_code == 401
    # The browser that changed the password gets a fresh cookie with the new version.
    assert me(client, session_token(response)).status_code == 200


def test_two_step_sign_in_needs_a_current_code_that_is_used_once(client):
    owner = signup(client)
    now = time.time()
    setup = client.post(f"{API}/auth/mfa/setup", headers=bearer(owner.token))
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")

    wrong = client.post(
        f"{API}/auth/mfa/enable", headers=bearer(owner.token), json={"code": "000000"}
    )
    assert wrong.status_code >= 400

    enabled = client.post(
        f"{API}/auth/mfa/enable",
        headers=bearer(owner.token),
        json={"code": totp.code_at(secret, now=now)},
    )
    assert enabled.status_code == 204
    assert me(client, owner.token).json()["user"]["mfa_enabled"] is True

    # Password alone is no longer enough.
    without_code = login(client, owner.email)
    assert without_code.status_code == 401
    assert without_code.json()["detail"] == MFA_REQUIRED

    wrong_code = login(client, owner.email, otp="000000")
    assert wrong_code.status_code == 401
    assert wrong_code.json()["detail"] == INVALID_CODE

    # The code that enrolled the app is spent: its time step can't sign in again.
    spent = login(client, owner.email, otp=totp.code_at(secret, now=now))
    assert spent.status_code == 401

    next_step = totp.code_at(secret, now=now + totp.STEP_SECONDS)
    assert login(client, owner.email, otp=next_step).status_code == 200
    assert login(client, owner.email, otp=next_step).status_code == 401


def test_disabling_two_step_needs_the_password_and_a_current_code(client):
    owner = signup(client)
    now = time.time()
    secret = client.post(f"{API}/auth/mfa/setup", headers=bearer(owner.token)).json()["secret"]
    # Enrol with the previous 30-second step, so the current step is still unused for disabling.
    enabled = client.post(
        f"{API}/auth/mfa/enable",
        headers=bearer(owner.token),
        json={"code": totp.code_at(secret, now=now - totp.STEP_SECONDS)},
    )
    assert enabled.status_code == 204

    wrong_password = client.post(
        f"{API}/auth/mfa/disable",
        headers=bearer(owner.token),
        json={"password": "not-the-password", "code": totp.code_at(secret, now=time.time())},
    )
    assert wrong_password.status_code >= 400

    disabled = client.post(
        f"{API}/auth/mfa/disable",
        headers=bearer(owner.token),
        json={"password": PASSWORD, "code": totp.code_at(secret, now=time.time())},
    )
    assert disabled.status_code == 204
    assert login(client, owner.email).status_code == 200


def test_one_account_can_be_guessed_only_a_few_times_a_minute_from_any_addresses(client):
    email = unique_email("guessed")
    statuses = [login(client, email, password=f"guess-{n:02d}-xx").status_code for n in range(11)]

    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429
