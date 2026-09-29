import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.auth.models import User


class ExtensionToken(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A token the Chrome extension signs in with (BS5). Only its SHA-256 is stored.

    It works only on the /extension/* endpoints, for one user, until it expires or the user
    revokes it. The extension finds its tenant through lookup_extension_token().
    """

    __tablename__ = "extension_tokens"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_extension_tokens_agency_id_id"),
        UniqueConstraint("token_hash", name="uq_extension_tokens_token_hash"),
        same_agency_fk("extension_tokens", "user_id", "users"),
        Index("ix_extension_tokens_agency_user", "agency_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID]
    label: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[str] = mapped_column(String(64))
    # The first characters, so the user can tell tokens apart ("spx_Ab3d").
    token_prefix: Mapped[str] = mapped_column(String(12))
    expires_at: Mapped[datetime]
    last_used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]

    user: Mapped["User"] = relationship(
        primaryjoin="ExtensionToken.user_id == User.id",
        foreign_keys="ExtensionToken.user_id",
        lazy="raise",
    )
