import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Enum, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk

if TYPE_CHECKING:
    from app.modules.auth.models import User


class MailboxSecurity(StrEnum):
    # Implicit TLS, usually port 465.
    SSL = "ssl"
    # Plain connection upgraded with STARTTLS, usually port 587.
    STARTTLS = "starttls"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class UserMailbox(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A recruiter's own outgoing mailbox (SMTP), so vendor emails come from them (BS5).

    One per user. The password is encrypted (app/core/secrets.py) and never returned.
    """

    __tablename__ = "user_mailboxes"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_user_mailboxes_agency_id_id"),
        UniqueConstraint("agency_id", "user_id", name="uq_user_mailboxes_user"),
        same_agency_fk("user_mailboxes", "user_id", "users"),
        CheckConstraint("smtp_port BETWEEN 1 AND 65535", name="port_range"),
    )

    user_id: Mapped[uuid.UUID]
    from_name: Mapped[str | None] = mapped_column(String(200))
    from_email: Mapped[str] = mapped_column(String(320))
    smtp_host: Mapped[str] = mapped_column(String(253))
    smtp_port: Mapped[int]
    security: Mapped[MailboxSecurity] = mapped_column(
        _enum(MailboxSecurity, "mailbox_security", 10)
    )
    username: Mapped[str] = mapped_column(String(320))
    secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    # The last successful sign-in (a test or a send). Null until one succeeds.
    verified_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(1000))
    last_used_at: Mapped[datetime | None]

    user: Mapped["User"] = relationship(
        primaryjoin="UserMailbox.user_id == User.id",
        foreign_keys="UserMailbox.user_id",
        lazy="raise",
    )
