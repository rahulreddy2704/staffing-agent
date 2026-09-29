"""The side-by-side diff of a tailored resume against its base, and a recruiter's edits.

The diff is what the panel shows: the summary before and after, skills moved up or left out,
and every bullet with its original, marked reworded, moved up or hidden. A recruiter's edits
go through the same trace check as the AI's (trace.py): an edit that adds a skill, number,
name or claim the base resume doesn't have is refused with the reason, and nothing is saved.
"""

import copy
from typing import Any

from app.core.errors import DomainError
from app.modules.matching.skills import canonical
from app.modules.preparation import trace
from app.modules.preparation.sections import BaseResume, sentences
from app.modules.preparation.tailoring import (
    JobFocus,
    piece_evidence,
    vocabulary,
    whole_evidence,
)

MAX_SUMMARY_SENTENCES = 6
MAX_PROBLEMS_SHOWN = 5


def _position(piece_id: str) -> int:
    return int(piece_id.rsplit("b", 1)[1])


def compute_diff(base: BaseResume, content: dict[str, Any]) -> dict[str, Any]:
    hidden = set(content.get("hidden") or [])
    before_skills = list(base.skills)
    after_skills = list(content.get("skills") or [])
    moved_up = [
        skill
        for index, skill in enumerate(after_skills)
        if skill in before_skills and before_skills.index(skill) > index
    ]
    bullets: list[dict[str, Any]] = []
    groups = [
        (base.roles[entry["index"]].label, entry["bullets"])
        for entry in content.get("experience") or []
        if entry["index"] < len(base.roles)
    ]
    groups += [
        (entry.get("name") or "Project", entry["bullets"])
        for entry in content.get("projects") or []
    ]
    for where, items in groups:
        for position, item in enumerate(items):
            piece = base.piece(item["id"])
            if piece is None:
                continue
            bullets.append(
                {
                    "id": item["id"],
                    "where": where,
                    "before": piece.text,
                    "after": item["text"],
                    "reworded": item["text"] != piece.text,
                    "moved_up": position < _position(item["id"]),
                    "hidden": item["id"] in hidden,
                }
            )
    summary_before = [piece.text for piece in base.summary]
    summary_after = [item["text"] for item in content.get("summary") or []]
    return {
        "summary": {
            "before": summary_before,
            "after": summary_after,
            "changed": summary_before != summary_after,
        },
        "skills": {
            "before": before_skills,
            "after": after_skills,
            "moved_up": moved_up,
            "left_out": [skill for skill in before_skills if skill not in after_skills],
        },
        "bullets": bullets,
        "counts": {
            "reworded": sum(1 for b in bullets if b["reworded"] and not b["hidden"]),
            "moved_up": sum(1 for b in bullets if b["moved_up"] and not b["hidden"]),
            "hidden": sum(1 for b in bullets if b["hidden"]),
        },
    }


def _bullet_items(content: dict[str, Any]) -> dict[str, dict[str, Any]]:
    items: dict[str, dict[str, Any]] = {}
    for entry in (*(content.get("experience") or []), *(content.get("projects") or [])):
        for item in entry["bullets"]:
            items[item["id"]] = item
    return items


def _hideable(content: dict[str, Any]) -> set[str]:
    ids = set(_bullet_items(content))
    for entry in content.get("experience") or []:
        if entry.get("environment"):
            ids.add(entry["environment"]["id"])
    ids |= {entry["id"] for entry in content.get("projects") or []}
    return ids


def _edit_summary(
    base: BaseResume, focus: JobFocus, content: dict[str, Any], text: str, problems: list[str]
) -> list[dict[str, Any]]:
    current = {item["text"]: item for item in content.get("summary") or []}
    original = {piece.text: piece.id for piece in base.summary}
    evidence = whole_evidence(base)
    words = vocabulary(base, focus)
    years = trace.years_numbers(base.years_experience)
    items: list[dict[str, Any]] = []
    parts = sentences(text)
    if len(parts) > MAX_SUMMARY_SENTENCES:
        problems.append(f"Keep the summary to {MAX_SUMMARY_SENTENCES} sentences.")
    for sentence in parts[:MAX_SUMMARY_SENTENCES]:
        if sentence in current:
            items.append(current[sentence])
        elif sentence in original:
            items.append({"text": sentence, "sources": [original[sentence]], "origin": "base"})
        elif reason := trace.check(sentence, evidence, vocabulary=words, allowed_numbers=years):
            problems.append(f'Summary, "{sentence[:80]}": {reason}')
        else:
            items.append({"text": sentence, "sources": [], "origin": "recruiter"})
    return items


def _edit_skills(base: BaseResume, skills: list[str], problems: list[str]) -> list[str]:
    known = {canonical(skill): skill for skill in base.skills}
    known.update({skill.lower(): skill for skill in base.skills})
    result: list[str] = []
    for skill in skills:
        match = known.get(skill.strip().lower()) or known.get(canonical(skill))
        if match is None:
            problems.append(f"Skills: \"{skill}\" isn't in the resume's skills.")
        elif match not in result:
            result.append(match)
    return result


def apply_edits(
    base: BaseResume,
    focus: JobFocus,
    content: dict[str, Any],
    *,
    summary: str | None = None,
    skills: list[str] | None = None,
    bullets: dict[str, str | None] | None = None,
    hidden: list[str] | None = None,
) -> dict[str, Any]:
    """The content with a recruiter's edits applied. A bullet set to None (or to its original
    text) goes back to the original. Raises DomainError, changing nothing, if any edit adds
    something the base resume doesn't have."""
    edited = copy.deepcopy(content)
    problems: list[str] = []
    if summary is not None:
        edited["summary"] = _edit_summary(base, focus, content, summary, problems)
    if skills is not None:
        edited["skills"] = _edit_skills(base, skills, problems)
    items = _bullet_items(edited)
    words = vocabulary(base, focus)
    for piece_id, text in (bullets or {}).items():
        piece, item = base.piece(piece_id), items.get(piece_id)
        if piece is None or item is None:
            problems.append(f"There's no bullet {piece_id}.")
            continue
        text = " ".join((text or "").split()) or piece.text
        evidence = piece_evidence(base, piece_id)
        reason = (
            trace.check(text, evidence, vocabulary=words)
            if text != piece.text and evidence
            else None
        )
        if reason:
            problems.append(f'"{text[:80]}": {reason}')
        else:
            item["text"], item["reworded"] = text, text != piece.text
    if hidden is not None:
        allowed = _hideable(edited)
        unknown = [piece_id for piece_id in hidden if piece_id not in allowed]
        problems += [f"There's nothing to hide called {piece_id}." for piece_id in unknown]
        edited["hidden"] = sorted(set(hidden) & allowed)
    if problems:
        shown = " ".join(problems[:MAX_PROBLEMS_SHOWN])
        more = len(problems) - MAX_PROBLEMS_SHOWN
        suffix = f" ({more} more)" if more > 0 else ""
        raise DomainError(f"These edits don't trace to the base resume: {shown}{suffix}")
    return edited
