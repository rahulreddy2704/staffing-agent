"""The candidate profile the AI reranker reads, built so protected attributes can't reach it.

- It comes from CandidateFacts, which never holds a name, contact details, location, work
  authorization, photo or age, and each candidate is labelled with an opaque key (c01, c02).
- Free text written by or about the candidate (the summary, role titles) is scrubbed: their
  name, email addresses, phone numbers, links, honorifics, gendered pronouns, family status
  and any stated age or birth year are removed.
- Roles show durations instead of dates, and education shows degrees without schools or
  graduation years.
"""

import re
from collections.abc import Iterable

from app.modules.matching.filters import JobCriteria
from app.modules.matching.scoring import CandidateFacts, RuleScore

MAX_SKILLS = 40
MAX_ROLES = 5
MAX_SUMMARY = 600
MAX_DESCRIPTION = 4_000

_EMAIL = re.compile(r"\S+@\S+\.\S+")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|net|org|io|dev)/\S*", re.I)
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d(?!\w)")
_HONORIFIC = re.compile(r"\b(?:mr|mrs|ms|miss|mx)\b\.?\s*", re.I)
_AGE = re.compile(
    r"\b(?:aged?\s+\d{1,2}|\d{1,2}[\s-]*(?:years?|yrs?)[\s-]*old|born\s+(?:in\s+)?\d{4})\b", re.I
)
_GENDERED = {
    "he": "they", "she": "they", "him": "them", "his": "their", "her": "their",
    "hers": "theirs", "himself": "themselves", "herself": "themselves",
}  # fmt: skip
_GENDERED_WORD = re.compile(r"\b(" + "|".join(_GENDERED) + r")\b", re.I)
_FAMILY = re.compile(
    r"\b(?:married|divorced|widowed|pregnant|pregnancy|maternity|paternity|mother|"
    r"father|mom|dad|wife|husband|son|daughter|children|kids)\b",
    re.I,
)


def scrub(text: str | None, name_tokens: Iterable[str] = ()) -> str:
    """Remove identifying and protected details from free text."""
    if not text:
        return ""
    text = _EMAIL.sub("[email]", text)
    text = _URL.sub("[link]", text)
    text = _PHONE.sub("[phone]", text)
    for token in sorted({t for t in name_tokens if len(t) >= 2}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(token)}\b", "the candidate", text, flags=re.I)
    text = _HONORIFIC.sub("", text)
    text = _AGE.sub("[removed]", text)
    text = _FAMILY.sub("[removed]", text)
    text = _GENDERED_WORD.sub(lambda m: _GENDERED[m.group(1).lower()], text)
    return re.sub(r"\s+", " ", text).strip()


def _years(value: float | None) -> str:
    if value is None:
        return "dates not given"
    return f"{value:.1f} yrs" if value < 10 else f"{value:.0f} yrs"


def candidate_profile(
    key: str, facts: CandidateFacts, rule: RuleScore, name_tokens: Iterable[str]
) -> str:
    lines = [f'<candidate key="{key}">', *profile_lines(facts, name_tokens)]
    lines += coverage_lines(rule, "their")
    lines.append("</candidate>")
    return "\n".join(lines)


def coverage_lines(rule: RuleScore, whose: str) -> list[str]:
    """What the text search found for the job's requirements, as evidence for the AI."""
    found = [item.skill for item in rule.coverage if item.found]
    missing = [item.skill for item in rule.coverage if not item.found]
    lines = []
    if found:
        lines.append(f"Requirements found in {whose} resume or skills: " + ", ".join(found))
    if missing:
        lines.append("Requirements not found: " + ", ".join(missing))
    return lines


def profile_lines(facts: CandidateFacts, name_tokens: Iterable[str]) -> list[str]:
    """The scrubbed profile, without any job's requirements (a hotlist adds them per job)."""
    names = list(name_tokens)
    lines = []
    if facts.title:
        lines.append(f"Current title: {scrub(facts.title, names)}")
    if facts.years is not None:
        lines.append(f"Total experience: {float(facts.years):g} years")
    if facts.skills:
        lines.append("Skills: " + ", ".join(scrub(s, names) for s in facts.skills[:MAX_SKILLS]))
    if facts.summary:
        lines.append("Summary: " + scrub(facts.summary, names)[:MAX_SUMMARY])
    roles = []
    for role in facts.roles[:MAX_ROLES]:
        title = scrub(role.title, names) or "Role"
        company = scrub(role.company, names)
        where = f" at {company}" if company else ""
        now = ", current" if role.current else ""
        roles.append(f"{title}{where} ({_years(role.years)}{now})")
    if roles:
        lines.append("Recent roles: " + "; ".join(roles))
    if facts.education:
        lines.append("Education: " + "; ".join(scrub(e, names) for e in facts.education))
    if facts.certifications:
        lines.append("Certifications: " + "; ".join(scrub(c, names) for c in facts.certifications))
    return lines


def job_section(criteria: JobCriteria) -> str:
    lines = ["<job>", f"Title: {criteria.title}"]
    if criteria.must_have:
        lines.append("Must-have requirements: " + "; ".join(criteria.must_have))
    if criteria.nice_to_have:
        lines.append("Nice to have: " + "; ".join(criteria.nice_to_have))
    if criteria.min_years is not None:
        lines.append(f"Minimum experience: {float(criteria.min_years):g} years")
    if criteria.employment_type is not None:
        lines.append(f"Employment: {criteria.employment_type.value.replace('_', ' ')}")
    if criteria.remote_type is not None:
        lines.append(f"Work arrangement: {criteria.remote_type.value}")
    if criteria.description:
        lines.append("Job order text:\n" + criteria.description[:MAX_DESCRIPTION])
    lines.append("</job>")
    return "\n".join(lines)
