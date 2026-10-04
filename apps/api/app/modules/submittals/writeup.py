"""The submittal write-up (C6): why this candidate fits, skills vs requirements, rate,
availability, work authorization and the pre-screen's highlights.

Everything but the "why this candidate fits" lines is read straight from the data: the skills
table from the resume and skills list (matching's CandidateSkills), the rate the recruiter
submits at, availability and work authorization from the pre-screen answers or the profile,
and the screen's score and client-safe highlights. Nothing is guessed: an unknown value is left out.

The fit lines are written by Claude (prompt `submittal_writeup`) from the job, the resume as
numbered pieces and the screen's notes, each line scrubbed of the candidate's name, contact
details and protected attributes (matching's scrub). Each line cites its sources and goes
through BS4's trace.check() against them; a line that fails is dropped and shown to the
recruiter. Without an API key, when the call fails, or when no line survives, the fit lines
are built from the data alone (rules mode).
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import field_validator

from app.ai.llm import LLMError, LLMNotConfiguredError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.modules.matching.profile import scrub
from app.modules.matching.skills import CandidateSkills
from app.modules.preparation import trace
from app.modules.preparation.sections import BaseResume
from app.modules.preparation.tailoring import (
    JobFocus,
    resume_message,
    summary_evidence,
    vocabulary,
    whole_evidence,
)
from app.modules.submittals.content import strip_contact_text
from app.modules.submittals.models import WriteupMode

logger = logging.getLogger(__name__)

PROMPT_NAME = "submittal_writeup"
EFFORT = "low"
MAX_TOKENS = 2_000
MAX_FIT = 4
MAX_LINE = 300
MAX_EVIDENCE = 160
SCREEN_SOURCE = "screen"


def _line(value: str) -> str:
    return " ".join(value.split())[:MAX_LINE]


class FitSentence(StructuredOutput):
    text: str
    source_ids: list[str]

    _text = field_validator("text")(_line)


class WriteupOutput(StructuredOutput):
    fit: list[FitSentence]


@dataclass(frozen=True)
class Screening:
    """A completed pre-screen (C5) for this candidate and job.

    `highlights` are client-safe lines built from the structured answers (service.py): only
    positive facts, never the rate ask, sponsorship needs or thin skills. `red_flags` are for
    the approver only."""

    score: int | None
    highlights: tuple[str, ...]
    red_flags: tuple[str, ...]
    completed_at: str | None
    start_weeks: float | None = None
    authorized: bool | None = None


@dataclass(frozen=True)
class Facts:
    base: BaseResume
    focus: JobFocus
    rate: str | None = None
    availability: str | None = None
    work_auth: str | None = None
    screening: Screening | None = None
    name_tokens: tuple[str, ...] = ()
    # The candidate's own emails, phones and profile link, stripped from any quoted line.
    contacts: tuple[str, ...] = ()


@dataclass
class Writeup:
    mode: WriteupMode
    content: dict[str, Any]
    blocked: list[dict[str, str]] = field(default_factory=list)
    prompt_id: str | None = None
    model: str | None = None
    warning: str | None = None


# --- Read from the data -----------------------------------------------------------------------


def _pieces(base: BaseResume) -> list[str]:
    """The resume's summary points, bullets and projects: never its header (name, contact)."""
    texts = [piece.text for piece in base.summary]
    for role in base.roles:
        texts += [bullet.text for bullet in role.bullets]
        texts += [role.environment.text] if role.environment else []
    for project in base.projects:
        texts += [project.name or "", *(bullet.text for bullet in project.bullets)]
    return [text for text in texts if text]


def _evidence_line(pieces: list[str], skill: str, contacts: tuple[str, ...]) -> str | None:
    """The first resume piece that shows the skill (matched as matching does, so "Java" isn't
    "JavaScript"), with any contact details stripped."""
    for text in pieces:
        if CandidateSkills([], text).evidence(skill):
            cleaned = strip_contact_text(text, contacts)
            if cleaned:
                return cleaned[:MAX_EVIDENCE]
    return None


def skills_table(
    base: BaseResume, focus: JobFocus, contacts: tuple[str, ...] = ()
) -> list[dict[str, Any]]:
    """Each required skill, and where the resume or skills list shows it (if it does)."""
    found = CandidateSkills(list(base.skills), base.text)
    pieces = _pieces(base)
    rows = []
    for item in found.coverage(list(focus.must_have), list(focus.nice_to_have)):
        evidence = None
        if item.evidence == "skills":
            evidence = "Listed in skills"
        elif item.evidence == "resume":
            evidence = _evidence_line(pieces, item.skill, contacts) or "On the resume"
        rows.append(
            {"skill": item.skill, "kind": item.kind, "found": item.found, "evidence": evidence}
        )
    return rows


def _fact(text: str | None, source: str, contacts: tuple[str, ...] = ()) -> dict[str, str] | None:
    """A client-facing fact; free text from the profile is stripped of contact details too."""
    text = strip_contact_text(text, contacts) if text else None
    return {"text": text, "source": source} if text else None


def availability(facts: Facts) -> dict[str, str] | None:
    weeks = facts.screening.start_weeks if facts.screening else None
    if weeks is not None:
        when = "right away" if weeks <= 0 else f"in about {weeks:g} week{'s' * (weeks != 1)}"
        return _fact(f"Can start {when}", "screening")
    return _fact(facts.availability, "profile", facts.contacts)


def work_auth(facts: Facts) -> dict[str, str] | None:
    if facts.work_auth and facts.work_auth != "Other":
        return _fact(facts.work_auth, "profile", facts.contacts)
    if facts.screening and facts.screening.authorized:
        return _fact("Authorized to work in the US", "screening")
    return None


def screening(facts: Facts) -> dict[str, Any] | None:
    screen = facts.screening
    if screen is None:
        return None
    return {
        "score": screen.score,
        "highlights": list(screen.highlights),
        # Shown to the approver, never sent to the client.
        "red_flags": list(screen.red_flags),
        "completed_at": screen.completed_at,
    }


def rules_fit(facts: Facts, table: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fit lines from the data alone."""
    lines = []
    must = [row for row in table if row["kind"] == "must"]
    shown = [row["skill"] for row in must if row["found"]]
    if shown:
        lines.append(
            {
                "text": f"Shows {len(shown)} of {len(must)} must-have skills: "
                + ", ".join(shown)
                + ".",
                "sources": ["skills"],
                "origin": "rules",
            }
        )
    years = trace.years_numbers(facts.base.years_experience)
    if years:
        lines.append(
            {
                "text": f"{next(iter(years))} years of total experience.",
                "sources": ["profile"],
                "origin": "rules",
            }
        )
    if facts.base.roles and (facts.base.roles[0].title or facts.base.roles[0].company):
        lines.append(
            {
                "text": f"Most recent role: {facts.base.roles[0].label}.",
                "sources": ["r0"],
                "origin": "rules",
            }
        )
    return lines


# --- AI: fit lines, traced --------------------------------------------------------------------


def message(facts: Facts) -> str:
    """What Claude reads: no name, contact details or protected attributes."""
    lines = resume_message(facts.base, facts.focus).splitlines()
    if facts.screening and facts.screening.highlights:
        lines += ["<screening>", *(f"[screen] {h}" for h in facts.screening.highlights)]
        lines.append("</screening>")
    tokens = [token for name in facts.name_tokens for token in name.split()]
    return "\n".join(scrub(line, tokens) if line.strip() else line for line in lines)


def _screen_text(facts: Facts) -> str:
    return "\n".join(facts.screening.highlights) if facts.screening else ""


def line_evidence(facts: Facts, sources: list[str]) -> trace.Evidence | None:
    """What a fit line may draw on: the resume pieces it cites, and the screen's notes."""
    resume_ids = [source for source in sources if source != SCREEN_SOURCE]
    parts = []
    if resume_ids:
        cited = summary_evidence(facts.base, resume_ids)
        if cited is None:
            return None
        parts.append(cited.text)
    if SCREEN_SOURCE in sources:
        parts.append(_screen_text(facts))
    parts = [part for part in parts if part]
    return trace.Evidence("\n".join(parts)) if parts else None


def whole(facts: Facts) -> trace.Evidence:
    """Everything the resume and screen say, for a recruiter's own fit line."""
    return trace.Evidence(whole_evidence(facts.base).text + "\n" + _screen_text(facts))


def check_line(facts: Facts, text: str, evidence: trace.Evidence) -> str | None:
    return trace.check(
        text,
        evidence,
        vocabulary=vocabulary(facts.base, facts.focus),
        allowed_numbers=trace.years_numbers(facts.base.years_experience),
    )


def accept(
    facts: Facts, output: WriteupOutput
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    kept: list[dict[str, Any]] = []
    blocked: list[dict[str, str]] = []
    for sentence in output.fit[: MAX_FIT + 2]:
        sources = list(dict.fromkeys(sentence.source_ids))
        evidence = line_evidence(facts, sources) if sources else None
        if evidence is None:
            reason = "It doesn't say which part of the resume it comes from."
        else:
            reason = check_line(facts, sentence.text, evidence)
        if reason:
            blocked.append({"text": sentence.text, "reason": reason})
        elif len(kept) < MAX_FIT:
            kept.append({"text": sentence.text, "sources": sources, "origin": "ai"})
    return kept, blocked


def build(facts: Facts, *, use_ai: bool = True) -> Writeup:
    table = skills_table(facts.base, facts.focus, facts.contacts)
    content = {
        "fit": rules_fit(facts, table),
        "skills": table,
        "rate": _fact(facts.rate, "submission"),
        "availability": availability(facts),
        "work_auth": work_auth(facts),
        "screening": screening(facts),
    }
    rules = Writeup(WriteupMode.RULES, content)
    if not use_ai:
        return rules
    prompt = load_prompt(PROMPT_NAME)
    try:
        result = get_llm().structured(
            WriteupOutput, message(facts), system=prompt, effort=EFFORT, max_tokens=MAX_TOKENS
        )
    except LLMNotConfiguredError:
        rules.warning = "AI write-up is off (no API key), so the fit lines come from the data."
        return rules
    except LLMError as exc:
        logger.warning("submittal write-up failed: %s", type(exc).__name__)
        rules.warning = "The AI write-up didn't answer, so the fit lines come from the data."
        return rules
    kept, blocked = accept(facts, result.output)
    if not kept:
        rules.blocked = blocked
        rules.warning = (
            "None of the AI's fit lines traced to the resume, so they come from the data."
        )
        return rules
    return Writeup(
        WriteupMode.AI,
        {**content, "fit": kept},
        blocked,
        prompt_id=prompt.id,
        model=result.model,
    )
