import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.security import create_access_token
from app.modules.auth.service import SIGNUP_UNAVAILABLE
from tests.support import (
    API,
    PASSWORD,
    actions,
    activity_rows,
    execute_as_owner,
    signup,
    unique_email,
)


def test_signup_creates_the_agency_and_its_owner(client, admin_engine):
    email = unique_email("Olivia.Owner").replace("example.com", "Example.COM")
    response = client.post(
        f"{API}/auth/signup",
        json={
            "agency_name": "  Acme Staffing ",
            "name": "Olivia Owner",
            "email": email,
            "password": PASSWORD,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "owner"
    assert body["user"]["email"] == email.lower()
    assert body["agency"]["name"] == "Acme Staffing"
    # The token is only in the httpOnly cookie, never in a body page scripts can read.
    assert "access_token" not in body
    assert set(body) == {"expires_at", "user", "agency"}

    cookie = response.headers["set-cookie"]
    assert cookie.startswith("sp_session=")
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()
    assert "Path=/" in cookie

    # The cookie alone authenticates the browser.
    me = client.get(f"{API}/auth/me")
    assert me.status_code == 200
    assert me.json()["agency"]["id"] == body["agency"]["id"]

    rows = {row["action"]: row for row in activity_rows(admin_engine, body["agency"]["id"])}
    assert set(rows) == {"agency.created", "user.created"}
    assert rows["user.created"]["metadata"] == {
        "email": email.lower(),
        "role": "owner",
        "via": "signup",
    }
    assert rows["agency.created"]["actor_user_id"] == body["user"]["id"]
    assert rows["agency.created"]["actor_type"] == "user"


def test_signup_rejects_an_email_that_is_already_registered(client):
    owner = signup(client)
    response = client.post(
        f"{API}/auth/signup",
        json={
            "agency_name": "Another Agency",
            "name": "Someone",
            "email": owner.email.upper(),
            "password": PASSWORD,
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"] == SIGNUP_UNAVAILABLE


@pytest.mark.parametrize(
    "field,value",
    [
        ("password", "short"),
        ("email", "not-an-email"),
        ("agency_name", "  "),
        ("name", ""),
        # Names reach email subjects and logs: no NUL, CR/LF or text-direction overrides.
        ("name", "Ana\x00"),
        ("name", "Ana\r\nBcc: victim@example.com"),
        ("agency_name", "Acme ‮yfitoN"),
    ],
)
def test_signup_validates_input(client, field, value):
    payload = {
        "agency_name": "Acme",
        "name": "Olivia",
        "email": unique_email(),
        "password": PASSWORD,
    }
    response = client.post(f"{API}/auth/signup", json=payload | {field: value})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == field


def test_login_starts_a_session_and_logs_it(client, admin_engine):
    owner = signup(client)
    response = client.post(
        f"{API}/auth/login", json={"email": owner.email.upper(), "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["id"] == owner.user_id
    assert body["user"]["last_login_at"] is not None
    assert "sp_session=" in response.headers["set-cookie"]
    assert client.get(f"{API}/auth/me").status_code == 200
    assert actions(admin_engine, owner.agency_id).count("user.logged_in") == 1


def test_login_failures_do_not_reveal_which_part_was_wrong(client, admin_engine, caplog):
    owner = signup(client)
    wrong_password = client.post(
        f"{API}/auth/login", json={"email": owner.email, "password": "wrong-password"}
    )
    stranger = unique_email()
    unknown_email = client.post(f"{API}/auth/login", json={"email": stranger, "password": PASSWORD})
    for response in (wrong_password, unknown_email):
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid email or password."}
        assert response.headers["www-authenticate"] == "Bearer"
    # Failed attempts are recorded: in the agency's log for a known user, in the app log
    # (with only a hash of the address) for an unknown email.
    failed = [
        r
        for r in activity_rows(admin_engine, owner.agency_id)
        if r["action"] == "user.login_failed"
    ]
    assert [(r["actor_type"], r["entity_id"], r["metadata"]) for r in failed] == [
        ("system", owner.user_id, {"reason": "wrong_password"})
    ]
    assert "unknown email" in caplog.text
    assert stranger not in caplog.text


def test_a_deactivated_user_is_locked_out(client, admin_engine):
    owner = signup(client)
    execute_as_owner(
        admin_engine, "UPDATE users SET is_active = false WHERE id = :id", id=owner.user_id
    )
    login = client.post(f"{API}/auth/login", json={"email": owner.email, "password": PASSWORD})
    assert login.status_code == 401
    assert login.json() == {"detail": "Invalid email or password."}
    assert client.get(f"{API}/auth/me", headers=owner.headers).status_code == 401
    failed = [
        r
        for r in activity_rows(admin_engine, owner.agency_id)
        if r["action"] == "user.login_failed"
    ]
    assert failed[0]["metadata"] == {"reason": "inactive"}


def test_me_requires_a_valid_session(client):
    owner = signup(client)
    assert client.get(f"{API}/auth/me").json() == {"detail": "Not signed in."}
    expired, _ = create_access_token(
        uuid.UUID(owner.user_id),
        uuid.UUID(owner.agency_id),
        now=datetime.now(UTC) - timedelta(days=3),
    )
    for token in ("garbage", expired):
        response = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
    assert client.get(f"{API}/auth/me", headers=owner.headers).status_code == 200


def test_update_me_changes_the_name_and_logs_it_once(client, admin_engine):
    owner = signup(client)
    response = client.patch(
        f"{API}/auth/me", json={"name": "  Olivia O'Neil "}, headers=owner.headers
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Olivia O'Neil"
    unchanged = client.patch(
        f"{API}/auth/me", json={"name": "Olivia O'Neil"}, headers=owner.headers
    )
    assert unchanged.status_code == 200
    updates = [
        r for r in activity_rows(admin_engine, owner.agency_id) if r["action"] == "user.updated"
    ]
    assert len(updates) == 1
    assert updates[0]["metadata"] == {"fields": ["name"]}


def test_logout_clears_the_session_cookie(client):
    owner = signup(client)
    client.post(f"{API}/auth/login", json={"email": owner.email, "password": PASSWORD})
    assert client.get(f"{API}/auth/me").status_code == 200
    response = client.post(f"{API}/auth/logout")
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert cookie.startswith('sp_session=""') or "Max-Age=0" in cookie
    assert client.get(f"{API}/auth/me").status_code == 401
