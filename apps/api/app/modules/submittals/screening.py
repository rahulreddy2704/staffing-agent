"""The pre-screen (C5) as a submittal sees it: score, client-safe highlights and red flags."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.prescreen.models import Prescreen, PrescreenStatus
from app.modules.submittals import writeup


def latest(db: Session, candidate_id: uuid.UUID, job_id: uuid.UUID) -> Prescreen | None:
    return db.scalar(
        select(Prescreen)
        .where(
            Prescreen.candidate_id == candidate_id,
            Prescreen.job_id == job_id,
            Prescreen.status == PrescreenStatus.COMPLETED,
        )
        .order_by(Prescreen.completed_at.desc().nulls_last(), Prescreen.id)
        .limit(1)
    )


def _answer(screen: Prescreen, key: str) -> object:
    answer = (screen.answers or {}).get(key)
    return answer.get("value") if isinstance(answer, dict) else None


def client_highlights(screen: Prescreen) -> tuple[str, ...]:
    """What the client may read from the screen: only positive facts, built from the answers
    (an allowlist, so red flags, sponsorship needs, the rate ask and thin skills never go)."""
    lines = []
    weeks = _answer(screen, "availability")
    if _answer(screen, "interest") is True:
        when = ""
        if isinstance(weeks, int | float):
            when = (
                "; can start right away" if weeks <= 0 else f"; can start in about {weeks:g} weeks"
            )
        lines.append(f"Interested{when}.")
    parts = []
    if _answer(screen, "work_auth") is True:
        parts.append("Authorized to work in the US")
    if _answer(screen, "sponsorship") is False:
        parts.append("no sponsorship needed")
    if _answer(screen, "location") is True:
        parts.append("fine with the location")
    if parts:
        text = "; ".join(parts) + "."
        lines.append(text[0].upper() + text[1:])
    strong: dict[int, list[str]] = {3: [], 2: []}
    for question in screen.questions or []:
        answer = (screen.answers or {}).get(question.get("key"))
        rating = answer.get("rating") if isinstance(answer, dict) else None
        if question.get("kind") == "skill" and rating in strong and question.get("skill"):
            strong[rating].append(question["skill"])
    said = [
        f"{words} {', '.join(strong[r])}"
        for r, words in ((3, "solid on"), (2, "some"))
        if strong[r]
    ]
    if said:
        lines.append("Skills: " + "; ".join(said) + ".")
    return tuple(lines)


def of(screen: Prescreen | None) -> writeup.Screening | None:
    if screen is None:
        return None
    weeks = _answer(screen, "availability")
    authorized = _answer(screen, "work_auth")
    return writeup.Screening(
        score=screen.fit_score,
        highlights=client_highlights(screen),
        red_flags=tuple(screen.red_flags or []),
        completed_at=screen.completed_at.isoformat() if screen.completed_at else None,
        start_weeks=float(weeks) if isinstance(weeks, int | float) else None,
        authorized=authorized if isinstance(authorized, bool) else None,
    )
