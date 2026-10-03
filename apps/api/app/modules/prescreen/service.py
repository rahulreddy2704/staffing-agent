"""The recruiter's side: a job's screens, one screen's transcript, and the agency settings."""

import uuid

from pydantic import ValidationError
from sqlalchemy import select

from app.core.errors import DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.prescreen import agency_settings
from app.modules.prescreen.models import Prescreen, PrescreenStatus, PrescreenTurn
from app.modules.prescreen.schemas import (
    AnswerOut,
    CandidateRef,
    PrescreenDetailOut,
    PrescreenOut,
    PrescreenSettingsIn,
    PrescreenSettingsOut,
    TurnOut,
)


def _out(screen: Prescreen, candidate: Candidate) -> PrescreenOut:
    active = screen.status is PrescreenStatus.ACTIVE
    return PrescreenOut(
        id=screen.id,
        job_id=screen.job_id,
        candidate=CandidateRef(id=candidate.id, full_name=candidate.full_name),
        status=screen.status,
        fit_score=screen.fit_score,
        summary=screen.summary,
        red_flags=screen.red_flags,
        knockouts=screen.knockouts,
        block_reason=screen.block_reason,
        answered=screen.current_index if active else len(screen.questions),
        total=len(screen.questions),
        created_at=screen.created_at,
        started_at=screen.started_at,
        completed_at=screen.completed_at,
        expires_at=screen.expires_at,
    )


def list_for_job(tenant: TenantContext, job_id: uuid.UUID) -> list[PrescreenOut]:
    """Newest first, so the first one per candidate is their latest."""
    db = tenant.db
    if db.get(JobOrder, job_id) is None:
        raise NotFoundError("Job not found.")
    rows = db.execute(
        select(Prescreen, Candidate)
        .join(Candidate, Candidate.id == Prescreen.candidate_id)
        .where(Prescreen.job_id == job_id)
        .order_by(Prescreen.created_at.desc(), Prescreen.id)
    ).all()
    return [_out(screen, candidate) for screen, candidate in rows]


def detail(tenant: TenantContext, prescreen_id: uuid.UUID) -> PrescreenDetailOut:
    db = tenant.db
    screen = db.get(Prescreen, prescreen_id)
    if screen is None:
        raise NotFoundError("Pre-screen not found.")
    candidate = db.get(Candidate, screen.candidate_id)
    job = db.get(JobOrder, screen.job_id)
    assert candidate is not None
    answers = []
    for question in screen.questions:
        entry = screen.answers.get(question["key"])
        if entry is None:
            continue
        answers.append(
            AnswerOut(
                key=question["key"],
                kind=question["kind"],
                question=question["text"],
                skill=question.get("skill"),
                answer=entry.get("text"),
                value=None if entry.get("pending") else entry.get("value"),
                rating=entry.get("rating"),
                follow_ups=entry.get("follow_ups", 0),
            )
        )
    turns = db.scalars(
        select(PrescreenTurn)
        .where(PrescreenTurn.prescreen_id == screen.id)
        .order_by(PrescreenTurn.position)
    )
    return PrescreenDetailOut(
        **_out(screen, candidate).model_dump(),
        job_title=job.title if job else None,
        answers=answers,
        turns=[TurnOut(role=t.role, body=t.body, created_at=t.created_at) for t in turns],
        prompt_id=screen.prompt_id,
    )


def settings_view(tenant: TenantContext) -> PrescreenSettingsOut:
    agency = tenant.db.get(Agency, tenant.agency_id)
    assert agency is not None
    return PrescreenSettingsOut(**agency_settings.load(agency).model_dump())


def update_settings(tenant: TenantContext, data: PrescreenSettingsIn) -> PrescreenSettingsOut:
    db = tenant.db
    fields = data.model_dump(exclude_unset=True)
    agency = db.scalar(select(Agency).where(Agency.id == tenant.agency_id).with_for_update())
    assert agency is not None
    stored = agency_settings.load(agency).model_dump() | {
        key: value for key, value in fields.items() if value is not None
    }
    try:
        agency_settings.store(agency, agency_settings.PrescreenSettings.model_validate(stored))
    except ValidationError as exc:
        raise DomainError(exc.errors()[0]["msg"].removeprefix("Value error, ")) from None
    log_activity(
        db,
        actor=tenant.actor,
        action="agency.prescreen_settings_updated",
        entity_type="agency",
        entity_id=agency.id,
        metadata={"fields": sorted(fields)},
    )
    db.commit()
    return settings_view(tenant)
