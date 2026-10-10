"""Onboarding service: checklist from real data, progress tracking."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.tenancy import TenantContext
from app.modules.auth.models import User, Agency
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.matching.models import Match
from app.modules.submittals.models import SubmittalPack

logger = logging.getLogger(__name__)


@dataclass
class ChecklistItem:
    id: str
    title: str
    description: str
    completed: bool
    metric: int  # Current count for this item


def get_onboarding_checklist(tenant: TenantContext) -> list[ChecklistItem]:
    """Build a checklist from real data: teams, candidates, jobs, matches, submittals."""
    db = tenant.db

    # Count real data
    team_count = db.scalar(
        select(func.count()).select_from(User).where(User.is_active)
    ) or 0
    candidate_count = db.scalar(
        select(func.count()).select_from(Candidate)
    ) or 0
    job_count = db.scalar(
        select(func.count()).select_from(JobOrder).where(JobOrder.is_active)
    ) or 0
    match_count = db.scalar(
        select(func.count()).select_from(Match)
    ) or 0
    submittal_count = db.scalar(
        select(func.count()).select_from(SubmittalPack)
    ) or 0

    items = [
        ChecklistItem(
            id="invite_team",
            title="Invite team members",
            description="Invite at least one team member",
            completed=team_count > 1,
            metric=team_count - 1,  # Subtract owner
        ),
        ChecklistItem(
            id="add_candidates",
            title="Add candidates",
            description="Import or add at least 10 candidates",
            completed=candidate_count >= 10,
            metric=candidate_count,
        ),
        ChecklistItem(
            id="create_job",
            title="Create a job",
            description="Post at least one job order",
            completed=job_count >= 1,
            metric=job_count,
        ),
        ChecklistItem(
            id="run_match",
            title="Run matching",
            description="Generate matches for a job",
            completed=match_count >= 1,
            metric=match_count,
        ),
        ChecklistItem(
            id="create_submittal",
            title="Create a submittal pack",
            description="Package and prepare at least one placement",
            completed=submittal_count >= 1,
            metric=submittal_count,
        ),
    ]

    return items


def get_onboarding_progress(tenant: TenantContext) -> dict:
    """Get onboarding progress as a summary."""
    items = get_onboarding_checklist(tenant)
    completed = sum(1 for item in items if item.completed)
    total = len(items)
    return {
        "completed": completed,
        "total": total,
        "percent": int(100 * completed / total) if total > 0 else 0,
        "items": [
            {
                "id": item.id,
                "title": item.title,
                "description": item.description,
                "completed": item.completed,
                "metric": item.metric,
            }
            for item in items
        ],
    }
