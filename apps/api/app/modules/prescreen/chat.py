"""The candidate's side: the public chat at /s/<token>. No HTTP here.

- The token (128 random bits) is the only key: lookup_prescreen_link finds the agency, then
  everything runs in that agency's tenant session.
- One question at a time; at most one follow-up per question. Each answer is read and applied
  under the screen's row lock (NOWAIT), so parallel posts to one token can't each start an AI
  call; only that one screen's row waits on the AI.
- Knockouts close the screen politely as soon as the answer that triggers one is settled.
- Every write is logged (system actor: the candidate isn't a user).
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, TooManyRequestsError
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency
from app.modules.candidates.models import Candidate
from app.modules.jobs.models import JobOrder
from app.modules.matching import profile
from app.modules.matching.filters import JobCriteria
from app.modules.outreach.rendering import first_name
from app.modules.prescreen import agency_settings, answers, results
from app.modules.prescreen.models import Prescreen, PrescreenStatus, PrescreenTurn, TurnRole

_TOKEN = re.compile(r"[0-9a-f]{32}")
MAX_ANSWERS = 60
MAX_PER_MINUTE = 20
LOCK_NOT_AVAILABLE = "55P03"
KNOCKOUT_KINDS = frozenset({"rate", "work_auth", "sponsorship"})


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class PublicView:
    agency_name: str
    job_title: str
    status: PrescreenStatus
    turns: list[tuple[TurnRole, str]]
    options: list[str]
    answered: int
    total: int
    expires_at: datetime


def log_event(db: Session, screen: Prescreen, action: str, **extra: object) -> None:
    log_activity(
        db,
        actor=Actor.system(),
        action=f"prescreen.{action}",
        entity_type="prescreen",
        entity_id=screen.id,
        metadata={"job_id": screen.job_id, "candidate_id": screen.candidate_id, **extra},
    )


def add_turn(
    db: Session, screen: Prescreen, role: TurnRole, body: str, key: str | None = None
) -> None:
    last = db.scalar(
        select(func.coalesce(func.max(PrescreenTurn.position), 0)).where(
            PrescreenTurn.prescreen_id == screen.id
        )
    )
    db.add(
        PrescreenTurn(
            id=uuid.uuid4(),
            prescreen_id=screen.id,
            position=(last or 0) + 1,
            role=role,
            question_key=key,
            body=body,
        )
    )
    db.flush()


def open_chat(db: Session, screen: Prescreen, *, name: str, job_title: str, agency: str) -> None:
    """The greeting and the first question."""
    count = len(screen.questions)
    add_turn(
        db,
        screen,
        TurnRole.ASSISTANT,
        f"Hi {name}! Thanks for your interest in the {job_title} role. I'm {agency}'s automated "
        f"assistant, with {count} quick questions; it takes about 5 minutes. Your recruiter "
        "will read your answers.",
    )
    first = screen.questions[0]
    add_turn(db, screen, TurnRole.ASSISTANT, first["text"], first["key"])


def expire(db: Session, screen: Prescreen) -> None:
    screen.status = PrescreenStatus.EXPIRED
    log_event(db, screen, "expired")


def _expired(screen: Prescreen) -> bool:
    return screen.status is PrescreenStatus.ACTIVE and screen.expires_at <= _now()


def _ids(token: str) -> tuple[uuid.UUID, uuid.UUID]:
    found = cross_tenant_lookup("lookup_prescreen_link", token) if _TOKEN.fullmatch(token) else None
    if found is None:
        raise NotFoundError("This link isn't valid.")
    return found.agency_id, found.prescreen_id


def _screen(db: Session, prescreen_id: uuid.UUID, *, lock: bool = False) -> Prescreen:
    stmt = select(Prescreen).where(Prescreen.id == prescreen_id)
    try:
        screen = db.scalar(stmt.with_for_update(nowait=True) if lock else stmt)
    except OperationalError as exc:
        if getattr(exc.orig, "sqlstate", None) != LOCK_NOT_AVAILABLE:
            raise
        raise ConflictError("Still reading your last answer. Try again in a moment.") from None
    # A cancelled screen's link was never sent.
    if screen is None or not screen.questions or screen.status is PrescreenStatus.CANCELLED:
        raise NotFoundError("This link isn't valid.")
    return screen


def _public(db: Session, screen: Prescreen) -> PublicView:
    agency, job = db.get(Agency, screen.agency_id), db.get(JobOrder, screen.job_id)
    turns = db.scalars(
        select(PrescreenTurn)
        .where(PrescreenTurn.prescreen_id == screen.id)
        .order_by(PrescreenTurn.position)
    )
    active = screen.status is PrescreenStatus.ACTIVE
    question = screen.questions[screen.current_index] if active else None
    return PublicView(
        agency_name=agency.name if agency else "",
        job_title=(job.title if job else None) or "this role",
        status=screen.status,
        turns=[(turn.role, turn.body) for turn in turns],
        options=list(question["options"]) if question else [],
        answered=screen.current_index if active else len(screen.questions),
        total=len(screen.questions),
        expires_at=screen.expires_at,
    )


def view(token: str) -> PublicView:
    agency_id, prescreen_id = _ids(token)
    with tenant_session(agency_id) as db:
        screen = _screen(db, prescreen_id)
        if _expired(screen):
            expire(db, screen)
            db.commit()
        return _public(db, screen)


def _check_rate(db: Session, screen: Prescreen) -> None:
    """Caps a runaway client (and AI spend). Timestamps are the database's own."""

    def candidate_turns(recent: bool = False) -> int:
        stmt = select(func.count()).where(
            PrescreenTurn.prescreen_id == screen.id, PrescreenTurn.role == TurnRole.CANDIDATE
        )
        if recent:
            stmt = stmt.where(PrescreenTurn.created_at > func.now() - timedelta(minutes=1))
        return db.scalar(stmt) or 0

    if candidate_turns() >= MAX_ANSWERS:
        raise TooManyRequestsError(
            "This chat has reached its limit. Your recruiter will be in touch."
        )
    if candidate_turns(recent=True) >= MAX_PER_MINUTE:
        raise TooManyRequestsError(
            "That's a lot of messages at once. Wait a moment, then try again."
        )


@dataclass(frozen=True, slots=True)
class _Snapshot:
    index: int
    question: dict[str, Any]
    pending: bool
    text: str
    job_section: str
    names: list[str]


def _snapshot(db: Session, screen: Prescreen, text: str) -> _Snapshot:
    if screen.status is not PrescreenStatus.ACTIVE:
        raise ConflictError("This chat is closed.")
    _check_rate(db, screen)
    question = screen.questions[screen.current_index]
    entry = screen.answers.get(question["key"]) or {}
    pending = bool(entry.get("pending"))
    combined = f"{entry['text']}\n{text}" if pending else text
    job, candidate = db.get(JobOrder, screen.job_id), db.get(Candidate, screen.candidate_id)
    section = profile.job_section(JobCriteria.from_job(job)) if job else ""
    names = (candidate.full_name or "").split() if candidate else []
    return _Snapshot(screen.current_index, question, pending, combined, section, names)


def _closing(status: PrescreenStatus, name: str, agency: str) -> str:
    if status is PrescreenStatus.COMPLETED:
        return (
            f"Thanks, {name}, that's everything. Your recruiter at {agency} will review your "
            "answers and get back to you."
        )
    if status is PrescreenStatus.DECLINED:
        return f"Thanks for letting us know, {name}. We'll stop here. Take care!"
    return (
        f"Thanks for your time, {name}. Based on your answers, this role may not be the right "
        f"fit, so we'll stop here. Your recruiter at {agency} may reach out about other roles."
    )


def close(db: Session, screen: Prescreen, status: PrescreenStatus, reasons: list[str]) -> None:
    job, agency = db.get(JobOrder, screen.job_id), db.get(Agency, screen.agency_id)
    candidate = db.get(Candidate, screen.candidate_id)
    assert job is not None and agency is not None
    settings = agency_settings.load(agency)
    pay = results.pay_of(job)
    fit = results.score(screen.questions, screen.answers, pay, settings.rate_tolerance_pct)
    flags = results.red_flags(screen.questions, screen.answers, pay, reasons)
    screen.status, screen.completed_at, screen.knockouts = status, _now(), reasons
    screen.fit_score, screen.red_flags = fit, flags
    screen.summary = results.summary(
        screen.questions, screen.answers, pay, fit=fit, flags=flags, reasons=reasons
    )
    name = first_name(candidate.full_name if candidate else None)
    add_turn(db, screen, TurnRole.ASSISTANT, _closing(status, name, agency.name))
    log_event(db, screen, status.value, fit_score=fit, knockouts=reasons)


def _settle(db: Session, screen: Prescreen, snap: _Snapshot, reading: answers.Reading) -> None:
    question, key = snap.question, snap.question["key"]
    entry: dict[str, Any] = {
        "text": snap.text,
        "value": reading.value,
        "follow_ups": 1 if snap.pending else 0,
    }
    if question["kind"] == "skill":
        entry |= {"rating": reading.rating, "evidence": reading.evidence}
        entry |= {"concern": reading.concern} if reading.concern else {}
        if reading.prompt_id:
            entry |= {"prompt_id": reading.prompt_id, "model": reading.model}
    screen.answers = {**screen.answers, key: entry}
    if question["kind"] == "interest" and reading.value is False:
        close(db, screen, PrescreenStatus.DECLINED, [])
        return
    reasons = []
    if question["kind"] in KNOCKOUT_KINDS:
        job, agency = db.get(JobOrder, screen.job_id), db.get(Agency, screen.agency_id)
        assert job is not None and agency is not None
        reasons = results.knockouts(
            screen.answers, results.pay_of(job), agency_settings.load(agency)
        )
    if reasons:
        close(db, screen, PrescreenStatus.KNOCKED_OUT, reasons)
        return
    screen.current_index += 1
    if screen.current_index >= len(screen.questions):
        close(db, screen, PrescreenStatus.COMPLETED, [])
        return
    following = screen.questions[screen.current_index]
    add_turn(db, screen, TurnRole.ASSISTANT, following["text"], following["key"])


def _read(snap: _Snapshot, reply: str) -> answers.Reading:
    question, follow_up = snap.question, not snap.pending
    if question["kind"] == "skill":
        return answers.review_skill(
            question,
            snap.text,
            job_section=snap.job_section,
            name_tokens=snap.names,
            can_follow_up=follow_up,
        )
    if snap.pending:
        # The reply to a follow-up ("Yes") is read on its own first: the first, unclear
        # reply in front of it would hide a leading yes or no.
        alone = answers.read(question, reply, can_follow_up=False)
        if alone.value is not None:
            return alone
    return answers.read(question, snap.text, can_follow_up=follow_up)


def answer(token: str, text: str) -> PublicView:
    """One answer at a time per screen: the row stays locked while the answer is read (the
    AI's review of a skill answer included), and a second answer sent meanwhile gets a 409
    at once, before any AI call."""
    text = text.strip()[: answers.MAX_ANSWER]
    if not text:
        raise ConflictError("Write an answer first.")
    agency_id, prescreen_id = _ids(token)
    with tenant_session(agency_id) as db:
        screen = _screen(db, prescreen_id, lock=True)
        if _expired(screen):
            expire(db, screen)
            db.commit()
            raise ConflictError("This link has expired. Reply to your recruiter's message instead.")
        snap = _snapshot(db, screen, text)
        reading = _read(snap, text)
        key = snap.question["key"]
        add_turn(db, screen, TurnRole.CANDIDATE, text, key)
        screen.started_at = screen.started_at or _now()
        if reading.vague and reading.follow_up:
            screen.answers = {**screen.answers, key: {"text": snap.text, "pending": True}}
            add_turn(db, screen, TurnRole.ASSISTANT, reading.follow_up, key)
        else:
            _settle(db, screen, snap, reading)
        log_event(db, screen, "answered", question=key)
        db.commit()
        return _public(db, screen)
