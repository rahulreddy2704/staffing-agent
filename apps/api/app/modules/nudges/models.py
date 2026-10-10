"""Follow-up nudges (C9): the agency's rules, the ledger of what each rule did, the recruiter's
follow-up list, and placements (the start dates the start-day rules count from).

A rule fires per subject and step: nudge_steps is unique on (rule, subject, step), so a second
beat run can't send the same nudge twice. A step that is due but doesn't go out is recorded
too (skipped or cancelled, with the reason), so the timeline says why nothing was sent.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    Enum,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, Timestamps, UUIDPrimaryKey
from app.core.tenancy import TenantScoped, same_agency_fk
from app.modules.candidates.models import RateUnit


class Trigger(StrEnum):
    # Candidate-facing: texted or emailed through the outreach path.
    OUTREACH_NO_REPLY = "outreach_no_reply"
    PRESCREEN_PENDING = "prescreen_pending"
    START_CONFIRM = "start_confirm"
    START_CHECKIN = "start_checkin"
    # Recruiter-facing: a task in the follow-up list, never sent to anyone.
    CLIENT_FOLLOWUP = "client_followup"
    GHOSTING_RISK = "ghosting_risk"


# A reply from the candidate ends these sequences (the start-day check-in is a fresh question).
REPLY_STOPS = (Trigger.OUTREACH_NO_REPLY, Trigger.PRESCREEN_PENDING, Trigger.START_CONFIRM)
STARTS = (Trigger.START_CONFIRM, Trigger.START_CHECKIN)
# The sequences ghosting risk is counted over.
NUDGED = (Trigger.OUTREACH_NO_REPLY, Trigger.PRESCREEN_PENDING)


class RuleChannel(StrEnum):
    # Text a candidate who agreed to texts, email the rest (as "contact top N" does).
    AUTO = "auto"
    SMS = "sms"
    EMAIL = "email"


class StepStatus(StrEnum):
    # Handed to the outreach path (or, for recruiter rules, a follow-up was created).
    FIRED = "fired"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class FollowUpKind(StrEnum):
    CLIENT_FOLLOWUP = "client_followup"
    GHOSTING_RISK = "ghosting_risk"


class FollowUpStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    DISMISSED = "dismissed"


class PlacementStatus(StrEnum):
    SCHEDULED = "scheduled"
    ACTIVE = "active"
    ENDED = "ended"
    CANCELLED = "cancelled"


def _enum(cls: type[StrEnum], name: str, length: int) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )


class NudgeRule(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """One rule per trigger and agency, created with defaults the first time it's read."""

    __tablename__ = "nudge_rules"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_nudge_rules_agency_id_id"),
        UniqueConstraint("agency_id", "trigger", name="uq_nudge_rules_trigger"),
        same_agency_fk("nudge_rules", "updated_by_user_id", "users"),
        CheckConstraint("delay_hours BETWEEN 0 AND 720", name="delay_range"),
        CheckConstraint("max_repeats BETWEEN 1 AND 5", name="repeats_range"),
        CheckConstraint("repeat_hours BETWEEN 1 AND 720", name="repeat_gap_range"),
    )

    trigger: Mapped[Trigger] = mapped_column(_enum(Trigger, "nudge_trigger", 20))
    enabled: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    # When it fires: hours after the message or link went out (no reply), hours before the
    # start (confirm) or after the start-day 9 am (check-in), hours without news (client), hours
    # after the last nudge (ghosting).
    delay_hours: Mapped[int]
    # How many times it may fire for one subject. For ghosting risk: how many unanswered nudges
    # make a flag.
    max_repeats: Mapped[int] = mapped_column(default=1, server_default=text("1"))
    # The gap between repeats.
    repeat_hours: Mapped[int] = mapped_column(default=24, server_default=text("24"))
    channel: Mapped[RuleChannel] = mapped_column(
        _enum(RuleChannel, "nudge_channel", 10), default=RuleChannel.AUTO
    )
    # The message candidates get; null for the recruiter-facing rules.
    subject: Mapped[str | None] = mapped_column(String(200))
    body: Mapped[str | None] = mapped_column(Text)
    # Nothing that happened before this is nudged: switching a rule on never reaches back.
    active_since: Mapped[datetime] = mapped_column(server_default=text("now()"))
    updated_by_user_id: Mapped[uuid.UUID | None]


class NudgeStep(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    __tablename__ = "nudge_steps"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_nudge_steps_agency_id_id"),
        UniqueConstraint("agency_id", "rule_id", "subject_id", "step", name="uq_nudge_steps_key"),
        same_agency_fk("nudge_steps", "rule_id", "nudge_rules"),
        same_agency_fk("nudge_steps", "candidate_id", "candidates"),
        same_agency_fk("nudge_steps", "job_id", "job_orders"),
        same_agency_fk("nudge_steps", "message_id", "outreach_messages"),
        CheckConstraint("step >= 1", name="step_positive"),
        Index("ix_nudge_steps_agency_candidate", "agency_id", "candidate_id"),
        Index("ix_nudge_steps_agency_fired", "agency_id", "fired_at"),
        Index("ix_nudge_steps_message", "agency_id", "message_id"),
        Index("ix_nudge_steps_subject", "agency_id", "subject_id"),
        Index("ix_nudge_steps_job", "agency_id", "job_id"),
    )

    rule_id: Mapped[uuid.UUID]
    # What the rule counts from: the message that went unanswered, the pre-screen, the
    # placement or the submission. No foreign key: it's one of four tables.
    subject_id: Mapped[uuid.UUID]
    step: Mapped[int]
    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID | None]
    status: Mapped[StepStatus] = mapped_column(_enum(StepStatus, "nudge_step_status", 10))
    # Why a step was skipped or cancelled (replied, job_closed, opted_out, limit_reached, ...).
    reason: Mapped[str | None] = mapped_column(String(60))
    due_at: Mapped[datetime]
    fired_at: Mapped[datetime]
    message_id: Mapped[uuid.UUID | None]


class FollowUp(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A task for a recruiter: remind the client, or a candidate who may have gone quiet."""

    __tablename__ = "follow_ups"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_follow_ups_agency_id_id"),
        UniqueConstraint("agency_id", "step_id", name="uq_follow_ups_step"),
        same_agency_fk("follow_ups", "step_id", "nudge_steps"),
        same_agency_fk("follow_ups", "candidate_id", "candidates"),
        same_agency_fk("follow_ups", "job_id", "job_orders"),
        same_agency_fk("follow_ups", "submission_id", "submissions"),
        same_agency_fk("follow_ups", "assigned_user_id", "users"),
        same_agency_fk("follow_ups", "resolved_by_user_id", "users"),
        CheckConstraint("(status = 'open') = (resolved_at IS NULL)", name="resolved_has_time"),
        Index("ix_follow_ups_agency_status", "agency_id", "status", "due_at"),
        Index("ix_follow_ups_agency_candidate", "agency_id", "candidate_id"),
        Index("ix_follow_ups_agency_job", "agency_id", "job_id"),
    )

    kind: Mapped[FollowUpKind] = mapped_column(_enum(FollowUpKind, "follow_up_kind", 20))
    status: Mapped[FollowUpStatus] = mapped_column(
        _enum(FollowUpStatus, "follow_up_status", 10),
        default=FollowUpStatus.OPEN,
        server_default=FollowUpStatus.OPEN.value,
    )
    step_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID | None]
    submission_id: Mapped[uuid.UUID | None]
    # The recruiter who owns it; unassigned ones are everybody's.
    assigned_user_id: Mapped[uuid.UUID | None]
    reason: Mapped[str] = mapped_column(String(300))
    due_at: Mapped[datetime]
    snoozed_until: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
    resolved_by_user_id: Mapped[uuid.UUID | None]
    # done, dismissed, or what closed it by itself: replied, status_changed, job_closed.
    resolution: Mapped[str | None] = mapped_column(String(30))


class Placement(UUIDPrimaryKey, TenantScoped, Timestamps, Base):
    """A submission marked placed, with when the person starts and the rates (recorded when
    the status is set). The start-day rules count from start_date."""

    __tablename__ = "placements"
    __table_args__ = (
        UniqueConstraint("agency_id", "id", name="uq_placements_agency_id_id"),
        UniqueConstraint("agency_id", "submission_id", name="uq_placements_submission"),
        same_agency_fk("placements", "submission_id", "submissions"),
        same_agency_fk("placements", "created_by_user_id", "users"),
        CheckConstraint("end_date IS NULL OR end_date >= start_date", name="end_after_start"),
        CheckConstraint(
            "coalesce(bill_rate, 0) >= 0 AND coalesce(pay_rate, 0) >= 0", name="rates_not_negative"
        ),
        CheckConstraint(
            "(bill_rate IS NULL AND pay_rate IS NULL) = (rate_unit IS NULL)", name="rates_have_unit"
        ),
        Index("ix_placements_agency_start", "agency_id", "status", "start_date"),
    )

    submission_id: Mapped[uuid.UUID]
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    bill_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    pay_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    rate_unit: Mapped[RateUnit | None] = mapped_column(_enum(RateUnit, "placement_rate_unit", 10))
    status: Mapped[PlacementStatus] = mapped_column(
        _enum(PlacementStatus, "placement_status", 10),
        default=PlacementStatus.SCHEDULED,
        server_default=PlacementStatus.SCHEDULED.value,
    )
    created_by_user_id: Mapped[uuid.UUID | None]
