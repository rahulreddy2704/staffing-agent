import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.core.tenancy import Tenant, TenantAdmin
from app.events.actor import Actor
from app.modules.auth.access import in_submission_scope, recruitment_only
from app.modules.nudges import actions, defaults, placements, rules
from app.modules.nudges.models import NudgeRule
from app.modules.nudges.schemas import (
    CountOut,
    DoneIn,
    FollowUpsOut,
    PlacementIn,
    PlacementOut,
    PreviewIn,
    PreviewOut,
    RuleOut,
    RulesOut,
    RuleUpdateIn,
    SnoozeIn,
)
from app.modules.submissions import service as submissions

router = APIRouter(tags=["nudges"])


def _rule_out(rule: NudgeRule) -> RuleOut:
    spec = defaults.SPEC[rule.trigger]
    return RuleOut.model_validate(rule).model_copy(
        update={
            "name": spec.name,
            "description": spec.description,
            "delay_label": spec.delay_label,
            "sends_messages": spec.sends_messages,
            "delay_range": spec.delay_range,
            "repeats_range": spec.repeats_range,
            "variables": list(defaults.variables_for(rule.trigger)) if spec.sends_messages else [],
        }
    )


@router.get("/nudges/rules", dependencies=[recruitment_only])
def list_rules(tenant: Tenant) -> RulesOut:
    items = rules.ensure(tenant.db, Actor.user(tenant.user_id))
    return RulesOut(items=[_rule_out(r) for r in items], variable_help=defaults.VARIABLE_HELP)


@router.patch("/nudges/rules/{rule_id}", dependencies=[recruitment_only])
def update_rule(rule_id: uuid.UUID, data: RuleUpdateIn, tenant: TenantAdmin) -> RuleOut:
    rules.ensure(tenant.db, tenant.actor)
    return _rule_out(rules.update(tenant, rule_id, data))


@router.post("/nudges/rules/preview", dependencies=[recruitment_only])
def preview_rule(data: PreviewIn, tenant: Tenant) -> PreviewOut:
    return rules.preview(tenant, data)


@router.get("/follow-ups", dependencies=[recruitment_only])
def list_follow_ups(
    tenant: Tenant, scope: Annotated[Literal["mine", "all"], Query()] = "mine"
) -> FollowUpsOut:
    return actions.list_follow_ups(tenant, scope)


@router.get("/follow-ups/count", dependencies=[recruitment_only])
def follow_up_count(tenant: Tenant) -> CountOut:
    return CountOut(count=actions.count(tenant))


@router.post("/follow-ups/{task_id}/dismiss", dependencies=[recruitment_only], status_code=204)
def dismiss(task_id: uuid.UUID, tenant: Tenant) -> None:
    actions.dismiss(tenant, task_id)


@router.post("/follow-ups/{task_id}/snooze", dependencies=[recruitment_only], status_code=204)
def snooze(task_id: uuid.UUID, data: SnoozeIn, tenant: Tenant) -> None:
    actions.snooze(tenant, task_id, data.hours)


@router.post("/follow-ups/{task_id}/done", dependencies=[recruitment_only], status_code=204)
def done(task_id: uuid.UUID, data: DoneIn, tenant: Tenant) -> None:
    actions.done(tenant, task_id, data.note)


@router.get("/submissions/{submission_id}/placement", dependencies=[in_submission_scope])
def get_placement(submission_id: uuid.UUID, tenant: Tenant) -> PlacementOut | None:
    submissions.get(tenant.db, submission_id)
    row = placements.get(tenant.db, submission_id)
    return PlacementOut.model_validate(row) if row else None


@router.put("/submissions/{submission_id}/placement", dependencies=[in_submission_scope])
def put_placement(submission_id: uuid.UUID, data: PlacementIn, tenant: Tenant) -> PlacementOut:
    """Add or change a placed submission's start date and rates."""
    db = tenant.db
    submission = submissions.get(db, submission_id)
    row = placements.record(db, submission, data, actor=tenant.actor, user_id=tenant.user_id)
    db.commit()
    return PlacementOut.model_validate(row)
