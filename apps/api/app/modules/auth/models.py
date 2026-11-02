import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.security import Role
from app.core.tenancy import TenantRoot, TenantScoped, same_agency_fk


def _role_type(name: str) -> Enum:
    return Enum(
        Role,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [m.value for m in members],
    )


class Agency(TenantRoot, Timestamps, Base):
    __tablename__ = "agencies"

    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(50), default="trial", server_default="trial")
    settings: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    # Job orders emailed to jobs+<token>@INBOUND_EMAIL_DOMAIN become draft jobs (C2). Random,
    # so strangers can't guess another agency's address; owners and admins can rotate it.
    inbound_email_token: Mapped[str] = mapped_column(
        String(32), unique=True, server_default=text("replace(gen_random_uuid()::text, '-', '')")
    )

    # The agency's own Twilio number (E.164), which texts go out from and replies come back
    # to (C4). Unique, because an incoming text is routed to the agency by the number it hit.
    sms_from_number: Mapped[str | None] = mapped_column(String(20), unique=True)

    @property
    def bench_sales_enabled(self) -> bool:
        """The Bench Sales section (BS0 onward). On unless an owner or admin turned it off."""
        return bool((self.settings or {}).get("bench_sales_enabled", True))

    @property
    def recruitment_enabled(self) -> bool:
        """The Recruitment features. New agencies get an explicit value at signup; one with
        none (created before the switch existed) keeps them on."""
        return bool((self.settings or {}).get("recruitment_enabled", True))


class User(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        # Target of same-agency foreign keys (see same_agency_fk).
        UniqueConstraint("agency_id", "id", name="uq_users_agency_id_id"),
    )

    # One account per email across the platform, so login needs only email + password.
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_role_type("user_role"))
    # Users are deactivated, never deleted: activities keep pointing at them.
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    # Every access token carries this number; bumping it signs out all of the user's sessions.
    session_version: Mapped[int] = mapped_column(default=0, server_default=text("0"))
    last_login_at: Mapped[datetime | None]
    # Two-step sign-in. The secret is encrypted with SECRETS_ENCRYPTION_KEY (core/secrets.py).
    # mfa_last_step stops a code from being used twice inside its time window.
    mfa_secret: Mapped[bytes | None] = mapped_column(LargeBinary)
    mfa_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mfa_last_step: Mapped[int | None] = mapped_column(BigInteger)

    @property
    def mfa_enabled(self) -> bool:
        return self.mfa_enabled_at is not None


class InviteStatus(StrEnum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    REVOKED = "revoked"
    EXPIRED = "expired"


class Invite(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "invites"
    __table_args__ = (
        CheckConstraint("email = lower(email)", name="email_lowercase"),
        CheckConstraint("role <> 'owner'", name="role_not_owner"),
        # At most one open invite per email per agency; re-inviting rotates its link.
        Index(
            "uq_invites_open_email",
            "agency_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
        same_agency_fk("invites", "invited_by_user_id", "users"),
        same_agency_fk("invites", "accepted_user_id", "users"),
    )

    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role] = mapped_column(_role_type("invite_role"))
    # The link token is derived from SECRET_KEY + id + nonce (never stored or queued); a new
    # nonce rotates the link. token_hash (SHA-256 of the token) finds the invite.
    token_nonce: Mapped[str] = mapped_column(String(32))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_user_id: Mapped[uuid.UUID | None]
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    accepted_user_id: Mapped[uuid.UUID | None]
    revoked_at: Mapped[datetime | None]

    # Relationships (not just foreign keys) also make the unit of work insert users first.
    invited_by: Mapped[User | None] = relationship(
        primaryjoin="Invite.invited_by_user_id == User.id",
        foreign_keys="Invite.invited_by_user_id",
    )
    accepted_user: Mapped[User | None] = relationship(
        primaryjoin="Invite.accepted_user_id == User.id",
        foreign_keys="Invite.accepted_user_id",
        lazy="raise",
    )

    @property
    def status(self) -> InviteStatus:
        if self.accepted_at is not None:
            return InviteStatus.ACCEPTED
        if self.revoked_at is not None:
            return InviteStatus.REVOKED
        if self.expires_at <= datetime.now(UTC):
            return InviteStatus.EXPIRED
        return InviteStatus.PENDING


class PasswordReset(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A one-time link an owner or admin makes for a teammate who can't sign in.

    The link is shown to the admin to pass on, never emailed. Its token is derived like an
    invite's (see Invite.token_nonce) and only its hash is stored.
    """

    __tablename__ = "password_resets"
    __table_args__ = (
        # At most one unused link per user; making another rotates it.
        Index(
            "uq_password_resets_open_user",
            "agency_id",
            "user_id",
            unique=True,
            postgresql_where=text("used_at IS NULL"),
        ),
        same_agency_fk("password_resets", "user_id", "users"),
        same_agency_fk("password_resets", "created_by_user_id", "users"),
    )

    user_id: Mapped[uuid.UUID]
    token_nonce: Mapped[str] = mapped_column(String(32))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_by_user_id: Mapped[uuid.UUID | None]
