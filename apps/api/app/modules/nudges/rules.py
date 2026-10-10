"""The agency's rules: created with defaults the first time they're read, then edited by
owners and admins. No HTTP here."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.jobs.models import JobOrder
from app.modules.nudges import defaults
from app.modules.nudges.models import NudgeRule, RuleChannel, Trigger
from app.modules.nudges.schemas import PreviewIn, PreviewOut, PreviewText, RuleUpdateIn
from app.modules.outreach import rendering, sending

SAMPLE = {
    "first_name": "Jordan",
    "job_title": "Senior Java Developer",
    "rate": "$70/hr",
    "location": "Dallas, TX (hybrid)",
    "start_date": "Monday, Oct 12",
    "screening_link": "https://app.example.com/s/abc123",
}


def _now() -> datetime:
    return datetime.now(UTC)


def ensure(db: Session, actor: Actor, now: datetime | None = None) -> list[NudgeRule]:
    """Every rule of the agency, adding any that don't exist yet. Commits only when it adds
    some (and logs it), so a read by two people at once creates each rule once."""
    now = now or _now()
    rows = {r.trigger: r for r in db.scalars(select(NudgeRule))}
    added = [spec for spec in defaults.SPECS if spec.trigger not in rows]
    for spec in added:
        rule = NudgeRule(
            id=uuid.uuid4(),
            trigger=spec.trigger,
            delay_hours=spec.delay_hours,
            max_repeats=spec.max_repeats,
            repeat_hours=spec.repeat_hours,
            channel=RuleChannel.AUTO,
            subject=spec.subject,
            body=spec.body,
            active_since=now,
        )
        try:
            with db.begin_nested():
                db.add(rule)
                db.flush()
        except IntegrityError:  # someone else created it a moment ago
            continue
        rows[spec.trigger] = rule
        log_activity(
            db,
            actor=actor,
            action="nudge_rule.created",
            entity_type="nudge_rule",
            entity_id=rule.id,
            metadata={"trigger": spec.trigger, "default": True},
        )
    if added:
        db.commit()
        rows = {r.trigger: r for r in db.scalars(select(NudgeRule))}
    return [rows[spec.trigger] for spec in defaults.SPECS if spec.trigger in rows]


def get(db: Session, rule_id: uuid.UUID) -> NudgeRule:
    rule = db.get(NudgeRule, rule_id)
    if rule is None:
        raise NotFoundError("Rule not found.")
    return rule


def update(tenant: TenantContext, rule_id: uuid.UUID, data: RuleUpdateIn) -> NudgeRule:
    db = tenant.db
    rule = db.scalar(select(NudgeRule).where(NudgeRule.id == rule_id).with_for_update())
    if rule is None:
        raise NotFoundError("Rule not found.")
    spec = defaults.SPEC[rule.trigger]
    changes = data.model_dump(exclude_unset=True)
    if not spec.sends_messages:
        changes.pop("subject", None)
        changes.pop("body", None)
        changes.pop("channel", None)
    for name, (low, high) in (
        ("delay_hours", spec.delay_range),
        ("max_repeats", spec.repeats_range),
    ):
        value = changes.get(name)
        if value is not None and not low <= value <= high:
            raise DomainError(f"{name.replace('_', ' ').capitalize()} must be {low} to {high}.")
    for name in ("delay_hours", "max_repeats", "repeat_hours", "enabled", "channel"):
        if name in changes and changes[name] is None:
            raise DomainError(f"{name.replace('_', ' ').capitalize()} can't be empty.")
    changed = {k: v for k, v in changes.items() if getattr(rule, k) != v}
    if not changed:
        return rule
    for name, value in changed.items():
        setattr(rule, name, value)
    if spec.sends_messages:
        problems = defaults.template_problems(rule.trigger, rule.channel, rule.subject, rule.body)
        if problems:
            raise DomainError(" ".join(problems))
    if changed.get("enabled") is True:
        rule.active_since = _now()  # switching a rule on never reaches back
    rule.updated_by_user_id = tenant.user_id
    log_activity(
        db,
        actor=tenant.actor,
        action="nudge_rule.updated",
        entity_type="nudge_rule",
        entity_id=rule.id,
        metadata={"trigger": rule.trigger, "fields": sorted(changed)},
    )
    db.commit()
    return rule


def preview(tenant: TenantContext, data: PreviewIn) -> PreviewOut:
    """The template as a candidate would see it, with sample values (or a real job's)."""
    db = tenant.db
    ctx = sending.sender(db, tenant.agency_id, tenant.user_id)
    problems = defaults.template_problems(data.trigger, data.channel, data.subject, data.body)
    values = sending.values(ctx, None, None) | SAMPLE
    if data.job_id is not None:
        job = db.get(JobOrder, data.job_id)
        if job is None:
            raise NotFoundError("Job not found.")
        values |= {k: v for k, v in sending.values(ctx, job, None).items() if v}
    try:
        subject = rendering.render(data.subject, values) if data.subject else None
        body = rendering.render(data.body or "", values)
    except rendering.MissingValueError as exc:
        return PreviewOut(
            text=None, email=None, problems=[*problems, f"No value for {{{{{exc.variable}}}}}."]
        )
    body = rendering.tidy(body)
    return PreviewOut(
        text=PreviewText(subject=None, body=body),
        email=PreviewText(subject=subject, body=body),
        problems=problems,
    )


def for_trigger(db: Session, trigger: Trigger) -> NudgeRule | None:
    return db.scalar(select(NudgeRule).where(NudgeRule.trigger == trigger))
