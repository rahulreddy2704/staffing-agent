"""Shared test helpers: accounts, raw database reads and the activity guard."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.ai.models import AiCall
from app.core.security import Role
from app.core.tenancy import TenantRoot, TenantScoped
from app.events.models import Activity
from app.modules.auth.models import Invite

API = "/api/v1"
PASSWORD = "correct-horse-battery-staple"


@dataclass(frozen=True)
class Account:
    token: str
    user_id: str
    agency_id: str
    email: str
    password: str = PASSWORD

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def unique_email(prefix: str = "user") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:10]}@example.com"


def new_invite(**overrides: Any) -> Invite:
    """An unsaved Invite with valid defaults, for tests that add rows directly."""
    values: dict[str, Any] = {
        "email": unique_email("new"),
        "role": Role.RECRUITER,
        "token_nonce": uuid.uuid4().hex,
        "token_hash": uuid.uuid4().hex + uuid.uuid4().hex,
        "expires_at": datetime.now(UTC) + timedelta(days=1),
    }
    return Invite(**(values | overrides))


def session_token(response: Any) -> str:
    """The session token, which the API only returns as the httpOnly cookie."""
    token = response.cookies.get("sp_session")
    assert token, "no sp_session cookie in the response"
    return token


def _account(response: Any, email: str) -> Account:
    body = response.json()
    assert "access_token" not in body
    return Account(
        token=session_token(response),
        user_id=body["user"]["id"],
        agency_id=body["agency"]["id"],
        email=email,
    )


def signup(
    client: TestClient, *, agency_name: str = "Acme Staffing", name: str = "Olivia Owner"
) -> Account:
    email = unique_email("owner")
    response = client.post(
        f"{API}/auth/signup",
        json={"agency_name": agency_name, "name": name, "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    account = _account(response, email)
    # Keep every request explicit about which account it uses.
    client.cookies.clear()
    return account


def create_invite(client: TestClient, inviter: Account, *, role: str = "recruiter") -> dict:
    response = client.post(
        f"{API}/invites",
        json={"email": unique_email(role), "role": role},
        headers=inviter.headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def token_of(invite: dict) -> str:
    return invite["invite_url"].rsplit("/", 1)[1]


def invite_and_accept(
    client: TestClient, inviter: Account, *, role: str = "recruiter", name: str = "Riley Recruiter"
) -> Account:
    invite = create_invite(client, inviter, role=role)
    response = client.post(
        f"{API}/invites/accept",
        json={"token": token_of(invite), "name": name, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    account = _account(response, invite["email"])
    client.cookies.clear()
    return account


def activity_rows(admin_engine: Engine, agency_id: str) -> list[dict[str, Any]]:
    """All activity rows of one agency, read through the owner connection (exempt from RLS)."""
    with admin_engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT id, action, entity_type, entity_id, actor_type, actor_user_id, metadata"
                " FROM activities WHERE agency_id = :agency_id"
            ),
            {"agency_id": agency_id},
        )
        return [
            {key: (str(v) if isinstance(v, uuid.UUID) else v) for key, v in row._mapping.items()}
            for row in rows
        ]


def actions(admin_engine: Engine, agency_id: str) -> list[str]:
    return sorted(row["action"] for row in activity_rows(admin_engine, agency_id))


def execute_as_owner(admin_engine: Engine, sql: str, **params: Any) -> None:
    """Change rows directly (test setup), bypassing the app and its activity log."""
    with admin_engine.begin() as conn:
        conn.execute(text(sql), params)


AUDITED_BY_ITSELF = (AiCall,)


class ActivityGuard:
    """Records commits that wrote tenant rows without also writing an activity row."""

    def __init__(self) -> None:
        self.violations: list[str] = []
        self._key = f"_activity_guard_{id(self)}"  # guards can be nested

    def install(self) -> None:
        event.listen(Session, "after_flush", self._after_flush)
        event.listen(Session, "after_commit", self._after_commit)
        event.listen(Session, "after_rollback", self._after_rollback)

    def uninstall(self) -> None:
        event.remove(Session, "after_flush", self._after_flush)
        event.remove(Session, "after_commit", self._after_commit)
        event.remove(Session, "after_rollback", self._after_rollback)

    def _after_flush(self, session: Session, flush_context: Any) -> None:
        state = session.info.setdefault(self._key, {"writes": set(), "activities": 0})
        for obj in session.new:
            if isinstance(obj, Activity):
                state["activities"] += 1
            elif isinstance(obj, AUDITED_BY_ITSELF):
                continue  # an AI audit row is the record of the call; it needs no activity row
            elif isinstance(obj, TenantScoped | TenantRoot):
                state["writes"].add(f"insert {type(obj).__name__}")
        for obj in session.dirty:
            if isinstance(obj, TenantScoped | TenantRoot) and session.is_modified(obj):
                state["writes"].add(f"update {type(obj).__name__}")
        for obj in session.deleted:
            if isinstance(obj, TenantScoped | TenantRoot):
                state["writes"].add(f"delete {type(obj).__name__}")

    def _after_commit(self, session: Session) -> None:
        if session.in_nested_transaction():
            return  # a SAVEPOINT was released; the real commit comes later
        state = session.info.pop(self._key, None)
        if state and state["writes"] and not state["activities"]:
            self.violations.append(", ".join(sorted(state["writes"])))

    def _after_rollback(self, session: Session) -> None:
        if session.in_nested_transaction():
            return
        session.info.pop(self._key, None)
