"""The rules score: 0-100 from facts a recruiter can check, with reasons written from them.

It ranks every retrieved candidate, picks who the AI reranks, and is the final score when the
AI is off or unavailable. Its inputs (CandidateFacts) have no name, contact details, age or
photo, so protected attributes can't reach it (rule 7).

    must-have coverage  50   found / required
    nice-to-have        10   found / listed (must-have coverage when the job lists none)
    experience          15   years / minimum, capped at 1 (0.4 when the years are unknown)
    relevance           20   title overlap, averaged with vector similarity when there is one
    location             5   remote or same city 1, same state 0.7, unknown 0.5

A candidate with none of the must-haves and no real title match isn't ranked at all
(worth_ranking): a keyword hit on "engineer" doesn't make an electrical engineer a Java lead.
"""

import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from app.modules.matching.filters import JobCriteria
from app.modules.matching.skills import CandidateSkills, SkillEvidence, normalize

WEIGHTS = {"must": 50, "nice": 10, "experience": 15, "relevance": 20, "location": 5}
UNKNOWN_EXPERIENCE = 0.4
PAST_ROLE_DISCOUNT = 0.8
MAX_SUMMARY = 300

# Words that say how senior a role is, not what it is.
_LEVEL_WORDS = frozenset(
    {
        "senior", "sr", "junior", "jr", "lead", "principal", "staff", "chief", "head", "associate",
        "entry", "level", "mid", "i", "ii", "iii", "iv", "1", "2", "3", "certified", "registered",
        "seasonal", "temporary", "temp", "remote", "contract", "the", "of", "and", "a", "an",
    }
)  # fmt: skip
_TITLE_SYNONYMS = {
    "developer": ("engineer",),
    "programmer": ("engineer",),
    "dev": ("engineer",),
    "swe": ("software", "engineer"),
    "engineering": ("engineer",),
    "rn": ("nurse",),
    "cna": ("nursing", "assistant"),
    "tech": ("technician",),
    "admin": ("administrator",),
    "qa": ("quality", "assurance"),
    "sdet": ("test", "automation", "engineer"),
}
# Role nouns shared by many unrelated jobs. They count for less in a title match, so
# "Electrical Engineer" barely matches "Java Developer".
GENERIC_WORDS = frozenset(
    {
        "engineer", "specialist", "analyst", "manager", "technician", "operator", "assistant",
        "coordinator", "representative", "administrator", "consultant", "officer", "worker",
        "clerk", "professional", "associate", "agent", "support",
    }
)  # fmt: skip
GENERIC_WEIGHT = 0.3
# worth_ranking(): the title match needed when no must-have is found.
MIN_TITLE_MATCH = 0.5


@dataclass(frozen=True, slots=True)
class Role:
    title: str | None
    company: str | None
    years: float | None
    current: bool


@dataclass
class CandidateFacts:
    """What matching knows about a candidate. No name, contact details, age or photo."""

    id: uuid.UUID
    title: str | None
    years: Decimal | None
    skills: list[str]
    summary: str | None
    city: str | None
    state: str | None
    roles: list[Role] = field(default_factory=list)
    education: list[str] = field(default_factory=list)
    certifications: list[str] = field(default_factory=list)
    # Used for skill evidence only; never sent to the AI (it holds the name and contacts).
    resume_text: str | None = None
    flags: list[str] = field(default_factory=list)
    similarity: float | None = None


@dataclass(frozen=True, slots=True)
class RuleScore:
    score: int
    coverage: list[SkillEvidence]
    summary: str
    strengths: list[str]
    gaps: list[str]
    must_found: int
    title_match: float


def title_words(value: str | None) -> set[str]:
    words: set[str] = set()
    for word in normalize(value or "").replace("/", " ").split():
        if word in _LEVEL_WORDS:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.update(_TITLE_SYNONYMS.get(word, (word,)))
    return words


def _weight(word: str) -> float:
    return GENERIC_WEIGHT if word in GENERIC_WORDS else 1.0


def title_overlap(job_title: str, title: str | None) -> float:
    """The weighted share of the job title's words (ignoring seniority) that `title` has."""
    wanted = title_words(job_title)
    if not wanted:
        return 0.0
    have = title_words(title)
    return sum(_weight(w) for w in wanted & have) / sum(_weight(w) for w in wanted)


def title_relevance(job_title: str, facts: CandidateFacts) -> float:
    """The best overlap across the current title and past roles (discounted)."""
    best = title_overlap(job_title, facts.title)
    for role in facts.roles:
        best = max(best, PAST_ROLE_DISCOUNT * title_overlap(job_title, role.title))
    return best


def _years(value: Decimal | float) -> str:
    return f"{float(value):g}"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _location(criteria: JobCriteria, facts: CandidateFacts) -> float:
    if not criteria.onsite:
        return 1.0
    if facts.city and criteria.city and facts.city.lower() == criteria.city.lower():
        return 1.0
    if facts.state and criteria.state and facts.state == criteria.state:
        return 0.7
    return 0.5


def candidate_skills(facts: CandidateFacts) -> CandidateSkills:
    """The candidate's skill evidence, prepared once (a hotlist scores it against many jobs)."""
    # Titles count as evidence too: "CVICU Nurse" shows ICU experience, "Staff RN" an RN.
    written = [facts.title, *(role.title for role in facts.roles), facts.summary, facts.resume_text]
    return CandidateSkills(facts.skills, "\n".join(t for t in written if t))


def score(
    criteria: JobCriteria,
    facts: CandidateFacts,
    similarity: float | None = None,
    *,
    skills: CandidateSkills | None = None,
) -> RuleScore:
    """`similarity` is the candidate's vector similarity scaled to 0-1 within this run.
    `skills` is candidate_skills(facts), when the caller has it already."""
    skills = skills or candidate_skills(facts)
    coverage = skills.coverage(list(criteria.must_have), list(criteria.nice_to_have))
    must = [item for item in coverage if item.kind == "must"]
    nice = [item for item in coverage if item.kind == "nice"]
    must_found = [item.skill for item in must if item.found]
    must_missing = [item.skill for item in must if not item.found]
    nice_found = [item.skill for item in nice if item.found]

    must_part = len(must_found) / len(must) if must else 1.0
    nice_part = len(nice_found) / len(nice) if nice else must_part
    if criteria.min_years is None or criteria.min_years <= 0:
        experience = 1.0
    elif facts.years is None:
        experience = UNKNOWN_EXPERIENCE
    else:
        experience = min(1.0, float(facts.years) / float(criteria.min_years))
    title_match = title_relevance(criteria.title, facts)
    relevance = title_match
    if similarity is not None:
        relevance = (relevance + similarity) / 2
    parts = {
        "must": must_part,
        "nice": nice_part,
        "experience": experience,
        "relevance": relevance,
        "location": _location(criteria, facts),
    }
    total = round(sum(WEIGHTS[name] * value for name, value in parts.items()))

    # The summary covers the must-haves and experience; the lists add what it doesn't say.
    # (The coverage chips and flags are shown separately, so they aren't repeated here.)
    summary: list[str] = []
    strengths: list[str] = []
    gaps: list[str] = []
    if must and not must_missing:
        summary.append(f"Has all {len(must)} must-haves" if len(must) > 1 else "Has the must-have")
    elif must:
        summary.append(
            f"{len(must_found)} of {len(must)} must-haves (missing {_join(must_missing)})"
        )
    if criteria.min_years and facts.years is not None:
        summary.append(f"{_years(facts.years)} yrs, {_years(criteria.min_years)}+ asked")
        if facts.years < criteria.min_years:
            short = criteria.min_years - facts.years
            gaps.append(f"{_years(short)} yrs short of the minimum")
    elif criteria.min_years:
        summary.append("experience not on file")
    elif facts.years is not None:
        strengths.append(f"{_years(facts.years)} yrs experience")
    if nice_found:
        strengths.append(f"Also has {_join(nice_found)}")
    if facts.title and title_overlap(criteria.title, facts.title) >= 0.5:
        strengths.append(f"Current title: {facts.title}")
    if _location(criteria, facts) == 1.0 and criteria.onsite:
        strengths.append(f"Based in {facts.city}")

    return RuleScore(
        score=max(0, min(100, total)),
        coverage=coverage,
        summary=" · ".join(summary)[:MAX_SUMMARY] or "Ranked on title and experience",
        strengths=strengths,
        gaps=gaps,
        must_found=len(must_found),
        title_match=title_match,
    )


def worth_ranking(rule: RuleScore) -> bool:
    """At least one must-have, or a title that really matches the job's."""
    return rule.must_found > 0 or rule.title_match >= MIN_TITLE_MATCH
