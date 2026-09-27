from types import SimpleNamespace

from sqlalchemy import text

from app.modules.auth.tasks import send_invite_email
from tests.support import (
    API,
    PASSWORD,
    actions,
    activity_rows,
    create_invite,
    execute_as_owner,
    invite_and_accept,
    signup,
    token_of,
    unique_email,
)


def _accept(client, token: str, name: str = "Riley Recruiter"):
    return client.post(
        f"{API}/invites/accept", json={"token": token, "name": name, "password": PASSWORD}
    )


def _preview(client, token: str):
    return client.post(f"{API}/invites/preview", json={"token": token})


def test_owner_invites_a_recruiter_and_the_email_goes_out(client, admin_engine, outbox):
    owner = signup(client)
    invite = create_invite(client, owner)
    assert invite["status"] == "pending"
    assert invite["role"] == "recruiter"
    assert invite["resent"] is False
    assert invite["invited_by"] == {"id": owner.user_id, "name": "Olivia Owner"}
    assert invite["invite_url"].startswith("http://web.test/invite/")

    assert len(outbox) == 1
    email = outbox[0]
    assert email.to == invite["email"]
    assert email.subject == "Olivia Owner invited you to join Acme Staffing on StaffPilot"
    assert invite["invite_url"] in email.text
    assert invite["invite_url"] in (email.html or "")

    assert actions(admin_engine, owner.agency_id) == sorted(
        ["agency.created", "user.created", "invite.created", "invite.sent"]
    )


def test_admins_can_invite_but_recruiters_cannot(client):
    owner = signup(client)
    admin = invite_and_accept(client, owner, role="admin", name="Avery Admin")
    create_invite(client, admin)
    recruiter = invite_and_accept(client, owner)
    denied = client.post(
        f"{API}/invites",
        json={"email": unique_email(), "role": "recruiter"},
        headers=recruiter.headers,
    )
    assert denied.status_code == 403
    assert client.get(f"{API}/invites", headers=recruiter.headers).status_code == 403


def test_invites_cannot_grant_the_owner_role(client):
    owner = signup(client)
    response = client.post(
        f"{API}/invites", json={"email": unique_email(), "role": "owner"}, headers=owner.headers
    )
    assert response.status_code == 422


def test_cannot_invite_someone_already_on_the_team(client):
    owner = signup(client)
    response = client.post(
        f"{API}/invites", json={"email": owner.email, "role": "admin"}, headers=owner.headers
    )
    assert response.status_code == 409


def test_reinviting_rotates_the_link(client, admin_engine, outbox):
    owner = signup(client)
    email = unique_email()
    first = client.post(
        f"{API}/invites", json={"email": email, "role": "recruiter"}, headers=owner.headers
    ).json()
    second = client.post(
        f"{API}/invites", json={"email": email.upper(), "role": "admin"}, headers=owner.headers
    )
    assert second.status_code == 201
    body = second.json()
    assert body["id"] == first["id"]
    assert body["resent"] is True
    assert body["role"] == "admin"
    assert _preview(client, token_of(first)).status_code == 404
    assert _preview(client, token_of(body)).status_code == 200
    assert [message.to for message in outbox] == [email, email]
    assert "invite.resent" in actions(admin_engine, owner.agency_id)


def test_preview_shows_who_is_invited_where(client):
    owner = signup(client, agency_name="Brightside Talent")
    invite = create_invite(client, owner, role="admin")
    response = _preview(client, token_of(invite))
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == invite["email"]
    assert body["role"] == "admin"
    assert body["agency_name"] == "Brightside Talent"


def test_accepting_creates_a_member_of_the_inviting_agency(client, admin_engine):
    owner = signup(client)
    invite = create_invite(client, owner)
    response = _accept(client, token_of(invite))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["role"] == "recruiter"
    assert body["user"]["email"] == invite["email"]
    assert body["agency"]["id"] == owner.agency_id
    assert "sp_session=" in response.headers["set-cookie"]

    members = client.get(f"{API}/users", headers=owner.headers).json()["items"]
    assert [m["role"] for m in members] == ["owner", "recruiter"]
    invites = client.get(f"{API}/invites", headers=owner.headers).json()["items"]
    assert invites[0]["status"] == "accepted"

    new_user = body["user"]["id"]
    rows = activity_rows(admin_engine, owner.agency_id)
    joined = next(r for r in rows if r["action"] == "user.created" and r["entity_id"] == new_user)
    assert joined["metadata"]["via"] == "invite"
    accepted = next(r for r in rows if r["action"] == "invite.accepted")
    assert accepted["actor_user_id"] == new_user

    assert _accept(client, token_of(invite)).status_code == 404
    login = client.post(f"{API}/auth/login", json={"email": invite["email"], "password": PASSWORD})
    assert login.status_code == 200


def test_expired_invites_cannot_be_used(client, admin_engine):
    owner = signup(client)
    invite = create_invite(client, owner)
    execute_as_owner(
        admin_engine,
        "UPDATE invites SET expires_at = now() - interval '1 minute' WHERE id = :id",
        id=invite["id"],
    )
    assert _preview(client, token_of(invite)).status_code == 404
    response = _accept(client, token_of(invite))
    assert response.status_code == 404
    assert response.json()["detail"] == "This invite link is invalid or has expired."
    listed = client.get(f"{API}/invites", headers=owner.headers).json()["items"]
    assert listed[0]["status"] == "expired"


def test_revoking_an_invite(client, admin_engine):
    owner = signup(client)
    invite = create_invite(client, owner)
    response = client.post(f"{API}/invites/{invite['id']}/revoke", headers=owner.headers)
    assert response.status_code == 200
    assert response.json()["status"] == "revoked"
    assert _accept(client, token_of(invite)).status_code == 404
    again = client.post(f"{API}/invites/{invite['id']}/revoke", headers=owner.headers)
    assert again.status_code == 200
    assert actions(admin_engine, owner.agency_id).count("invite.revoked") == 1

    accepted = create_invite(client, owner)
    assert _accept(client, token_of(accepted)).status_code == 201
    conflict = client.post(f"{API}/invites/{accepted['id']}/revoke", headers=owner.headers)
    assert conflict.status_code == 409
    missing = client.post(
        f"{API}/invites/00000000-0000-0000-0000-000000000000/revoke", headers=owner.headers
    )
    assert missing.status_code == 404


def test_accepting_fails_if_the_email_registered_elsewhere_meanwhile(client):
    owner = signup(client)
    invite = create_invite(client, owner)
    taken = client.post(
        f"{API}/auth/signup",
        json={
            "agency_name": "Elsewhere",
            "name": "Same Person",
            "email": invite["email"],
            "password": PASSWORD,
        },
    )
    assert taken.status_code == 201
    client.cookies.clear()
    response = _accept(client, token_of(invite))
    assert response.status_code == 409
    listed = client.get(f"{API}/invites", headers=owner.headers).json()["items"]
    assert listed[0]["status"] == "pending"


def _nonce(admin_engine, invite_id: str) -> str:
    with admin_engine.connect() as conn:
        return conn.execute(
            text("SELECT token_nonce FROM invites WHERE id = :id"), {"id": invite_id}
        ).scalar_one()


def test_the_email_task_skips_superseded_links_and_closed_invites(client, admin_engine, outbox):
    owner = signup(client)
    email = unique_email()
    first = client.post(
        f"{API}/invites", json={"email": email, "role": "recruiter"}, headers=owner.headers
    ).json()
    first_nonce = _nonce(admin_engine, first["id"])
    client.post(f"{API}/invites", json={"email": email, "role": "recruiter"}, headers=owner.headers)
    assert len(outbox) == 2
    # A delayed task from before the resend must not send the old link.
    send_invite_email(owner.agency_id, first["id"], first_nonce)
    assert len(outbox) == 2

    revoked = create_invite(client, owner)
    revoked_nonce = _nonce(admin_engine, revoked["id"])
    client.post(f"{API}/invites/{revoked['id']}/revoke", headers=owner.headers)
    send_invite_email(owner.agency_id, revoked["id"], revoked_nonce)
    assert len(outbox) == 3


def test_the_link_token_never_goes_through_the_task_queue(client, monkeypatch):
    queued: list[tuple] = []
    monkeypatch.setattr(
        "app.modules.auth.service.send_invite_email",
        SimpleNamespace(delay=lambda *args: queued.append(args)),
    )
    owner = signup(client)
    invite = create_invite(client, owner)
    assert len(queued) == 1
    assert queued[0][:2] == (owner.agency_id, invite["id"])
    assert all(token_of(invite) not in str(arg) for arg in queued[0])


def test_the_link_is_only_shown_to_the_inviter_when_email_is_not_really_sent(
    client, configure, outbox
):
    configure(email_backend="sendgrid", sendgrid_api_key="SG.test")
    owner = signup(client)
    invite = create_invite(client, owner)
    assert invite["invite_url"] is None
    # The invitee still gets a working link by email.
    link = next(word for word in outbox[0].text.split() if "/invite/" in word)
    assert _preview(client, link.rsplit("/", 1)[1]).status_code == 200


def test_resending_has_a_cooldown_and_invites_have_a_daily_cap(client, configure):
    configure(invite_resend_cooldown_seconds="60", invite_daily_limit="3")
    owner = signup(client)
    email = unique_email()
    first = client.post(
        f"{API}/invites", json={"email": email, "role": "recruiter"}, headers=owner.headers
    )
    assert first.status_code == 201
    again = client.post(
        f"{API}/invites", json={"email": email, "role": "recruiter"}, headers=owner.headers
    )
    assert again.status_code == 429
    create_invite(client, owner)
    create_invite(client, owner)
    over = client.post(
        f"{API}/invites", json={"email": unique_email(), "role": "recruiter"}, headers=owner.headers
    )
    assert over.status_code == 429
    assert over.json()["detail"] == "Your agency has reached today's invite limit."
