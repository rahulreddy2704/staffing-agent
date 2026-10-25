"""A consultant's yes, no or negotiating on the four points a vendor needs before submitting them
(mockup C): location, work type, pay rate and availability."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, Enum, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.outreach.models import NEW_TOKEN


class Answer(StrEnum):
    YES = "yes"
    NO = "no"
    NEGOTIATING = "negotiating"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class ConsultantConfirmation(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One consultant checked against one requirement. `token` is the key of the public link."""

    __tablename__ = "consultant_confirmations"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_consultant_confirmations_agency_id_id"),
        UniqueConstraint(
            "agency_id",
            "job_id",
            "candidate_id",
            name="uq_consultant_confirmations_agency_job_candidate",
        ),
        UniqueConstraint("token", name="uq_consultant_confirmations_token"),
        same_agency_fk("consultant_confirmations", "job_id", "job_orders"),
        same_agency_fk("consultant_confirmations", "candidate_id", "candidates"),
        same_agency_fk("consultant_confirmations", "created_by_user_id", "users"),
        CheckConstraint("token ~ '^[0-9a-f]{32}$'", name="token_format"),
        CheckConstraint("notes IS NULL OR length(notes) <= 1000", name="notes_length"),
    )

    job_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    token: Mapped[str] = mapped_column(String(32), server_default=text(NEW_TOKEN))
    location: Mapped[Answer | None] = mapped_column(_enum(Answer, "consultant_answer_location", 20))
    work_type: Mapped[Answer | None] = mapped_column(
        _enum(Answer, "consultant_answer_work_type", 20)
    )
    pay_rate: Mapped[Answer | None] = mapped_column(_enum(Answer, "consultant_answer_pay_rate", 20))
    availability: Mapped[Answer | None] = mapped_column(
        _enum(Answer, "consultant_answer_availability", 20)
    )
    notes: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None]
    answered_at: Mapped[datetime | None]
    created_by_user_id: Mapped[uuid.UUID | None]
