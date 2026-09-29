"""Tailoring a base resume for one job (rule 14: reword, reorder and emphasize only).

Two modes:
- rules: the base resume reordered. Skills that are the job's must-haves come first (then
  nice-to-haves), and each role's bullets and the projects are sorted by how many of the job's
  skills they show. Wording is unchanged. Always available.
- ai: rules, plus Claude (prompt `resume_tailor`) rewrites the summary and rewords bullets.
  The model sees the base resume as numbered pieces (sections.py) and answers by id, so it
  can't add a role, an employer or a date: those come from the parse. Every line it writes
  goes through trace.check() against its sources; a failing bullet keeps its original words
  and a failing summary sentence is dropped. What was refused is kept for the recruiter.

Without an API key, or when the call fails, tailoring falls back to rules with a warning.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import field_validator

from app.ai.llm import LLMError, LLMNotConfiguredError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.modules.jobs.models import JobOrder
from app.modules.matching.skills import CandidateSkills
from app.modules.preparation import trace
from app.modules.preparation.models import TailoringMode
from app.modules.preparation.sections import BaseResume, Piece, Project, Role

logger = logging.getLogger(__name__)

PROMPT_NAME = "resume_tailor"
TAILOR_EFFORT = "medium"
TAILOR_MAX_TOKENS = 8_000
MAX_DESCRIPTION_CHARS = 6_000
MAX_SUMMARY_SENTENCES = 4
MAX_LINE_CHARS = 600
CONTENT_VERSION = 1
# Source ids a summary sentence may cite besides the resume's pieces.
SKILLS_SOURCE = "skills"
TITLE_SOURCE = "title"


def _line(value: str) -> str:
    return " ".join(value.split())[:MAX_LINE_CHARS]


class BulletRewrite(StructuredOutput):
    id: str
    text: str

    _text = field_validator("text")(_line)


class SummarySentence(StructuredOutput):
    text: str
    source_ids: list[str]

    _text = field_validator("text")(_line)


class TailorOutput(StructuredOutput):
    summary: list[SummarySentence]
    bullets: list[BulletRewrite]


@dataclass(frozen=True)
class JobFocus:
    """What tailoring reads from a job order."""

    title: str
    must_have: tuple[str, ...]
    nice_to_have: tuple[str, ...]
    description: str

    @classmethod
    def from_job(cls, job: JobOrder) -> "JobFocus":
        return cls(
            title=job.title or "",
            must_have=tuple(job.must_have_skills or []),
            nice_to_have=tuple(job.nice_to_have_skills or []),
            description=(job.description_raw or "")[:MAX_DESCRIPTION_CHARS],
        )

    def relevance(self, text: str) -> int:
        """2 per must-have skill the text shows, 1 per nice-to-have."""
        found = CandidateSkills([], text)
        must = sum(2 for skill in self.must_have if found.evidence(skill))
        return must + sum(1 for skill in self.nice_to_have if found.evidence(skill))


@dataclass
class Tailoring:
    mode: TailoringMode
    content: dict[str, Any]
    blocked: list[dict[str, str]] = field(default_factory=list)
    prompt_id: str | None = None
    model: str | None = None
    warning: str | None = None


# --- Evidence: what each tailored line may draw on -----------------------------------------


def vocabulary(base: BaseResume, focus: JobFocus) -> list[str]:
    seen: dict[str, None] = {}
    for skill in (*focus.must_have, *focus.nice_to_have, *base.skills):
        seen.setdefault(skill, None)
    return list(seen)


def _role_context(role: Role) -> list[str]:
    parts = [role.title, role.company, role.location]
    if role.environment:
        parts.append(role.environment.text)
    return [part for part in parts if part]


def piece_evidence(base: BaseResume, piece_id: str) -> trace.Evidence | None:
    """A bullet's evidence: the bullet, plus its role's title, employer and environment (or
    its project's name). None for an unknown id."""
    piece = base.piece(piece_id)
    if piece is None:
        return None
    parts = [piece.text]
    role = base.role_of(piece_id)
    if role is not None:
        parts += _role_context(role)
    project = base.project_of(piece_id)
    if project is not None and project.name:
        parts.append(project.name)
    return trace.Evidence("\n".join(parts))


def summary_evidence(base: BaseResume, source_ids: list[str]) -> trace.Evidence | None:
    """A summary sentence's evidence: the pieces it cites (and the skills list or current
    title when cited). None when it cites nothing that exists."""
    parts: list[str] = []
    for source_id in source_ids:
        if source_id == SKILLS_SOURCE:
            parts.append(", ".join(base.skills))
        elif source_id == TITLE_SOURCE:
            parts.append(base.title or "")
        elif (piece := base.piece(source_id)) is not None:
            parts.append(piece.text)
            role = base.role_of(source_id)
            parts += _role_context(role) if role else []
        else:
            return None
    parts = [part for part in parts if part]
    return trace.Evidence("\n".join(parts)) if parts else None


def whole_evidence(base: BaseResume) -> trace.Evidence:
    """Everything the base resume says, for a recruiter's own summary."""
    parts = [base.title or "", ", ".join(base.skills), base.text]
    for role in base.roles:
        parts += _role_context(role)
    return trace.Evidence("\n".join(part for part in parts if part))


# --- Rules: reorder only --------------------------------------------------------------------


def order_skills(skills: tuple[str, ...] | list[str], focus: JobFocus) -> list[str]:
    """Must-have skills first (in the job's order), then nice-to-haves, then the rest as the
    resume lists them."""

    def rank(position: int, skill: str) -> tuple[int, int]:
        own = CandidateSkills([skill], None)
        for group, wanted in ((0, focus.must_have), (1, focus.nice_to_have)):
            for index, required in enumerate(wanted):
                if own.evidence(required):
                    return group, index
        return 2, position

    return [skill for _, skill in sorted(enumerate(skills), key=lambda item: rank(*item))]


def _by_relevance[T](items: list[T], text_of: Any, focus: JobFocus) -> list[T]:
    # sorted() is stable: equally relevant items keep the resume's order.
    return sorted(items, key=lambda item: -focus.relevance(text_of(item)))


def _bullets_json(bullets: list[Piece], rewrites: dict[str, str]) -> list[dict[str, Any]]:
    return [
        {"id": b.id, "text": rewrites.get(b.id, b.text), "reworded": b.id in rewrites}
        for b in bullets
    ]


def _project_text(project: Project) -> str:
    return " ".join([project.name or "", *(b.text for b in project.bullets)])


def build_content(
    base: BaseResume,
    focus: JobFocus,
    *,
    summary: list[dict[str, Any]] | None = None,
    rewrites: dict[str, str] | None = None,
) -> dict[str, Any]:
    """The tailored document. `summary` items are {"text", "sources", "origin"}; without one
    the base summary is used as is. `rewrites` maps bullet ids to accepted new wording."""
    rewrites = rewrites or {}
    if summary is None:
        summary = [{"text": p.text, "sources": [p.id], "origin": "base"} for p in base.summary]
    experience = []
    for role in base.roles:
        bullets = _by_relevance(list(role.bullets), lambda b: rewrites.get(b.id, b.text), focus)
        experience.append(
            {
                "index": role.index,
                "title": role.title,
                "company": role.company,
                "location": role.location,
                "start_date": role.start_date,
                "end_date": role.end_date,
                "is_current": role.is_current,
                "bullets": _bullets_json(bullets, rewrites),
                "environment": (
                    {"id": role.environment.id, "text": role.environment.text}
                    if role.environment
                    else None
                ),
            }
        )
    projects = [
        {
            "id": project.id,
            "name": project.name,
            "bullets": _bullets_json(
                _by_relevance(list(project.bullets), lambda b: rewrites.get(b.id, b.text), focus),
                rewrites,
            ),
        }
        for project in _by_relevance(list(base.projects), _project_text, focus)
    ]
    return {
        "version": CONTENT_VERSION,
        "base_resume_id": base.resume_id,
        "header": {"name": base.name, "title": base.title, "location": base.location},
        "summary": summary,
        "skills": order_skills(base.skills, focus),
        "experience": experience,
        "projects": projects,
        "education": list(base.education),
        "certifications": list(base.certifications),
        "hidden": [],
    }


# --- AI: reword, traced ---------------------------------------------------------------------


def _resume_message(base: BaseResume, focus: JobFocus) -> str:
    lines = ["<job>", f"Title: {focus.title}"]
    lines.append(f"Must-have skills: {', '.join(focus.must_have) or 'none listed'}")
    lines.append(f"Nice-to-have skills: {', '.join(focus.nice_to_have) or 'none listed'}")
    lines += ["Description:", focus.description or "(none)", "</job>", "<resume>"]
    years = trace.years_numbers(base.years_experience)
    lines.append(f"[title] Current title: {base.title or 'not stated'}")
    lines.append(f"Total years of experience: {next(iter(years)) if years else 'not stated'}")
    lines.append(f"[skills] Skills: {', '.join(base.skills) or 'none listed'}")
    if base.summary:
        lines.append("Summary:")
        lines += [f"[{p.id}] {p.text}" for p in base.summary]
    for role in base.roles:
        end = "present" if role.is_current else role.end_date or "?"
        lines.append(f"Role r{role.index}: {role.label} ({role.start_date or '?'} to {end})")
        if role.environment:
            lines.append(f"[{role.environment.id}] Environment: {role.environment.text}")
        lines += [f"[{b.id}] {b.text}" for b in role.bullets]
    for project in base.projects:
        lines.append(f"[{project.id}] Project: {project.name or 'unnamed'}")
        lines += [f"[{b.id}] {b.text}" for b in project.bullets]
    lines.append("</resume>")
    return "\n".join(lines)


def accept(
    base: BaseResume, focus: JobFocus, output: TailorOutput
) -> tuple[list[dict[str, Any]] | None, dict[str, str], list[dict[str, str]]]:
    """The model's lines that trace to their sources: (summary or None, rewrites, blocked)."""
    words = vocabulary(base, focus)
    years = trace.years_numbers(base.years_experience)
    blocked: list[dict[str, str]] = []
    summary: list[dict[str, Any]] = []
    for sentence in output.summary[: MAX_SUMMARY_SENTENCES + 2]:
        sources = list(dict.fromkeys(sentence.source_ids))
        evidence = summary_evidence(base, sources) if sources else None
        if evidence is None:
            reason = "It doesn't say which part of the resume it comes from."
        else:
            reason = trace.check(sentence.text, evidence, vocabulary=words, allowed_numbers=years)
        if reason:
            blocked.append({"where": "summary", "text": sentence.text, "reason": reason})
        elif len(summary) < MAX_SUMMARY_SENTENCES:
            summary.append({"text": sentence.text, "sources": sources, "origin": "ai"})
    rewrites: dict[str, str] = {}
    for bullet in output.bullets:
        piece = base.piece(bullet.id)
        evidence = piece_evidence(base, bullet.id)
        if piece is None or evidence is None or not _is_bullet(bullet.id):
            blocked.append(
                {"where": bullet.id, "text": bullet.text, "reason": "There's no such bullet."}
            )
            continue
        if bullet.text == piece.text or bullet.id in rewrites:
            continue
        reason = trace.check(bullet.text, evidence, vocabulary=words)
        if reason:
            blocked.append({"where": bullet.id, "text": bullet.text, "reason": reason})
        else:
            rewrites[bullet.id] = bullet.text
    return (summary or None), rewrites, blocked


def _is_bullet(piece_id: str) -> bool:
    head, sep, tail = piece_id.partition("b")
    return bool(sep) and tail.isdigit() and head[:1] in ("r", "p") and head[1:].isdigit()


def tailor(base: BaseResume, focus: JobFocus, *, use_ai: bool = True) -> Tailoring:
    rules = Tailoring(TailoringMode.RULES, build_content(base, focus))
    if not use_ai:
        return rules
    prompt = load_prompt(PROMPT_NAME)
    try:
        result = get_llm().structured(
            TailorOutput,
            _resume_message(base, focus),
            system=prompt,
            effort=TAILOR_EFFORT,
            max_tokens=TAILOR_MAX_TOKENS,
        )
    except LLMNotConfiguredError:
        rules.warning = "AI tailoring is off (no API key), so the resume was only reordered."
        return rules
    except LLMError as exc:
        logger.warning("resume tailoring failed: %s", type(exc).__name__)
        rules.warning = "AI tailoring didn't answer, so the resume was only reordered. Try again."
        return rules
    summary, rewrites, blocked = accept(base, focus, result.output)
    content = build_content(base, focus, summary=summary, rewrites=rewrites)
    return Tailoring(TailoringMode.AI, content, blocked, prompt_id=prompt.id, model=result.model)
