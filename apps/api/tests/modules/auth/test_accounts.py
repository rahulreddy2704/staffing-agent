import uuid

import pytest

from app.core.errors import ConflictError
from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.modules.auth import accounts
from tests.support import (
    API,
    PASSWORD,
    actions,
    create_invite,
    execute_as_owner,
    invite_and_accept,
    signup,
    token_of,
    unique_email,
)

NEW_PASSWORD = "a-brand-new-passphrase"


def _signup(client, **extra):
    body = {
        "agency_name": "Acme Staffing",
        "name": "Olivia Owner",
        "email": unique_email("owner"),
        "password": PASSWORD,
    }
    return client.post(f"{API}/auth/signup", json=body | extra)


def _login(client, email: str, password: str = PASSWORD):
    response = client.post(f"{API}/auth/login", json={"email": email, "password": password})
    client.cookies.clear()
    return response


def _token(reset_url: str) -> str:
    return reset_url.rsplit("/", 1)[1]


def test_signup_needs_the_access_code_when_one_is_set(client, configure):
    configure(signup_code="pilot-access-code-0123")
    assert _signup(client).status_code == 403
    wrong = _signup(client, signup_code="pilot-access-code-0124")
    assert wrong.status_code == 403
    assert wrong.json() == {"detail": "Signup is by invitation. Check your access code."}
    assert _signup(client, signup_code="pilot-access-code-0123").status_code == 201


def test_invites_still_work_with_an_access_code(client, configure):
    owner = signup(client)
    configure(signup_code="pilot-access-code-0123")
    recruiter = invite_and_accept(client, owner)
    assert client.get(f"{API}/auth/me", headers=recruiter.headers).status_code == 200


def test_login_and_signup_are_rate_limited_per_ip(client, configure):
    configure(auth_rate_limit_per_minute="3")
    for _ in range(3):
        assert _login(client, "nobody@example.com", "wrong").status_code == 401
    limited = _login(client, "nobody@example.com", "wrong")
    assert limited.status_code == 429
    assert limited.json() == {"detail": "Too many attempts. Wait a minute and try again."}
    # Signup counts separately.
    assert _signup(client).status_code == 201


def test_change_password(client, admin_engine):
    owner = signup(client)
    url = f"{API}/auth/change-password"
    wrong = client.post(
        url, json={"current_password": "nope", "new_password": NEW_PASSWORD}, headers=owner.headers
    )
    assert wrong.status_code == 400
    weak = client.post(
        url, json={"current_password": PASSWORD, "new_password": "short"}, headers=owner.headers
    )
    assert weak.status_code == 422
    ok = client.post(
        url,
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers=owner.headers,
    )
    assert ok.status_code == 204
    assert _login(client, owner.email).status_code == 401
    assert _login(client, owner.email, NEW_PASSWORD).status_code == 200
    # Every older session ends, including the one the change was made from. The browser keeps
    # working through the fresh cookie the response sets.
    assert client.get(f"{API}/auth/me", headers=owner.headers).status_code == 401
    fresh = ok.cookies.get("sp_session")
    assert client.get(f"{API}/auth/me", cookies={"sp_session": fresh}).status_code == 200
    assert "user.password_changed" in actions(admin_engine, owner.agency_id)


def test_deactivating_signs_the_user_out_and_reactivating_restores_access(client, admin_engine):
    owner = signup(client)
    admin = invite_and_accept(client, owner, role="admin")
    recruiter = invite_and_accept(client, owner)
    assert client.get(f"{API}/auth/me", headers=recruiter.headers).status_code == 200

    off = client.post(f"{API}/users/{recruiter.user_id}/deactivate", headers=admin.headers)
    assert off.status_code == 200, off.text
    assert off.json()["is_active"] is False
    # The session they already had stops working on the next request.
    assert client.get(f"{API}/auth/me", headers=recruiter.headers).status_code == 401
    assert _login(client, recruiter.email).status_code == 401

    on = client.post(f"{API}/users/{recruiter.user_id}/reactivate", headers=admin.headers)
    assert on.json()["is_active"] is True
    assert client.get(f"{API}/auth/me", headers=recruiter.headers).status_code == 200
    logged = actions(admin_engine, owner.agency_id)
    assert "user.deactivated" in logged and "user.reactivated" in logged


def test_deactivation_rules(client, admin_engine):
    owner = signup(client)
    admin = invite_and_accept(client, owner, role="admin")
    recruiter = invite_and_accept(client, owner)
    other_agency = signup(client)

    def deactivate(actor, user_id):
        return client.post(f"{API}/users/{user_id}/deactivate", headers=actor.headers)

    assert deactivate(owner, owner.user_id).status_code == 409  # never yourself
    assert deactivate(admin, owner.user_id).status_code == 403  # admins can't touch owners
    assert deactivate(recruiter, admin.user_id).status_code == 403  # recruiters can't at all
    assert deactivate(owner, other_agency.user_id).status_code == 404  # another agency's user

    # Owners can manage each other, reactivating included.
    execute_as_owner(
        admin_engine, "UPDATE users SET role = 'owner' WHERE id = :id", id=admin.user_id
    )
    assert deactivate(admin, owner.user_id).status_code == 200
    back = client.post(f"{API}/users/{owner.user_id}/reactivate", headers=admin.headers)
    assert back.status_code == 200 and back.json()["is_active"] is True


def test_the_last_active_owner_cannot_be_deactivated(client, admin_engine):
    owner = signup(client)
    second = invite_and_accept(client, owner, role="admin")
    execute_as_owner(
        admin_engine, "UPDATE users SET role = 'owner' WHERE id = :id", id=second.user_id
    )
    # The race the lock covers: `second` deactivated `owner` just after `owner`'s own request
    # was authenticated, and that request now tries to deactivate `second`.
    execute_as_owner(
        admin_engine, "UPDATE users SET is_active = false WHERE id = :id", id=owner.user_id
    )
    agency_id = uuid.UUID(owner.agency_id)
    with tenant_session(agency_id) as db:
        tenant = TenantContext(
            db=db, agency_id=agency_id, user_id=uuid.UUID(owner.user_id), role=Role.OWNER
        )
        with pytest.raises(ConflictError, match="at least one active owner"):
            accounts.set_active(tenant, uuid.UUID(second.user_id), active=False)


def test_admin_reset_link_sets_a_new_password_once(client, admin_engine):
    owner = signup(client)
    admin = invite_and_accept(client, owner, role="admin")
    recruiter = invite_and_accept(client, owner)

    created = client.post(f"{API}/users/{recruiter.user_id}/password-reset", headers=admin.headers)
    assert created.status_code == 201, created.text
    url = created.json()["reset_url"]
    assert url.startswith("http://web.test/reset/")
    token = _token(url)

    preview = client.post(f"{API}/password-resets/preview", json={"token": token})
    assert preview.status_code == 200
    assert preview.json()["email"] == recruiter.email
    assert preview.json()["agency_name"] == "Acme Staffing"

    done = client.post(
        f"{API}/password-resets/complete", json={"token": token, "password": NEW_PASSWORD}
    )
    assert done.status_code == 204
    assert _login(client, recruiter.email, NEW_PASSWORD).status_code == 200
    again = client.post(
        f"{API}/password-resets/complete", json={"token": token, "password": "another-passphrase"}
    )
    assert again.status_code == 404
    logged = actions(admin_engine, owner.agency_id)
    assert "user.password_reset_created" in logged and "user.password_reset" in logged


def test_a_new_reset_link_replaces_the_old_one_and_links_expire(client, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    path = f"{API}/users/{recruiter.user_id}/password-reset"
    first = _token(client.post(path, headers=owner.headers).json()["reset_url"])
    second = _token(client.post(path, headers=owner.headers).json()["reset_url"])
    preview = f"{API}/password-resets/preview"
    assert client.post(preview, json={"token": first}).status_code == 404
    assert client.post(preview, json={"token": second}).status_code == 200

    execute_as_owner(admin_engine, "UPDATE password_resets SET expires_at = now()")
    assert client.post(preview, json={"token": second}).status_code == 404


def test_who_may_make_reset_links(client):
    owner = signup(client)
    admin = invite_and_accept(client, owner, role="admin")
    recruiter = invite_and_accept(client, owner)
    other_agency = signup(client)

    def reset(actor, user_id):
        return client.post(f"{API}/users/{user_id}/password-reset", headers=actor.headers)

    assert reset(recruiter, admin.user_id).status_code == 403
    assert reset(admin, owner.user_id).status_code == 403
    assert reset(owner, owner.user_id).status_code == 409
    assert reset(owner, other_agency.user_id).status_code == 404
    assert reset(owner, admin.user_id).status_code == 201


def test_system_status_is_booleans_for_admins_only(client, configure):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    configure(anthropic_api_key="sk-test", signup_code="pilot-access-code-0123")
    status = client.get(f"{API}/system/status", headers=owner.headers)
    assert status.json() == {
        "ai_key": True,
        "embeddings_key": False,
        "email_backend_real": False,
        "sms_backend_real": False,
        "storage_s3": False,
        "signup_code_set": True,
        "virus_scan": False,
    }
    assert client.get(f"{API}/system/status", headers=recruiter.headers).status_code == 403


def test_system_status_reports_a_configured_virus_scanner(client, configure):
    owner = signup(client)
    configure(clamav_host="clamd.internal")
    status = client.get(f"{API}/system/status", headers=owner.headers)
    assert status.json()["virus_scan"] is True


def test_invite_links_are_not_reset_links(client):
    owner = signup(client)
    token = token_of(create_invite(client, owner))
    assert client.post(f"{API}/password-resets/preview", json={"token": token}).status_code == 404
