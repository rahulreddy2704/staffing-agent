"""Reading one answer: what it says (by rules), and whether to ask once more.

Rules read every answer that decides anything: yes/no, the rate, the start date. The AI
(prompt `prescreen_answer`) only reviews skill answers, for depth and a follow-up question,
and must quote the answer for what it claims. Any AI failure falls back to the rules.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any

from pydantic import field_validator

from app.ai.grounding import SourceText
from app.ai.llm import LLMError, get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.core.config import get_settings
from app.modules.matching import profile

logger = logging.getLogger(__name__)

PROMPT_NAME = "prescreen_answer"
MAX_ANSWER = 1_000
MAX_FOLLOW_UP = 200
YES_NO_KINDS = frozenset({"interest", "work_auth", "sponsorship", "location", "rtr"})
# The AI may never talk about pay, offers or outcomes, or ask about protected attributes.
FORBIDDEN = re.compile(
    r"\$|\b(salary|pay|paid|rate|offer|guarantee\w*|promise\w*|compensation|bonus|benefits?|"
    r"hire|hired|visa|citizen\w*|age|old|married|religio\w*|gender|pregnan\w*|nationality)\b",
    re.I,
)

_UNSURE = re.compile(
    r"\b(not sure|maybe|depends|unsure|do ?n[o']?t know|idk|possibly|might|perhaps)\b"
)
_NO_PROBLEM = re.compile(r"\b(no problem|no issue|not a problem|no worries)\b")
_STRICT_NO = re.compile(r"^(no|nope|nah|n|never|negative)\b")
_STRICT_YES = re.compile(r"^(yes|yeah|yep|yup|ya|sure|correct|y)\b")
_NEGATION = re.compile(r"\b(not|never|cannot|cant|wont|dont)\b|n't\b")
_AFFIRM = re.compile(
    r"^(i am|i'm|im|i can|i will|i would|i'd|i do|i have|absolutely|definitely|of course|"
    r"certainly|ok|okay)\b"
)
_NOT_AUTHORIZED = re.compile(r"\bnot (legally )?authori[sz]ed\b|\bno work (permit|authori)")
_AUTHORIZED = re.compile(
    r"\b(citizen|green ?card|permanent resident|gc|ead|h-?1-?b|opt|tn|authori[sz]ed)\b"
)
_NO_NEED = re.compile(r"\b(do ?n[o']?t|wo ?n[o']?t|will not|never|no) (need|require)")
_NEEDS_SPONSOR = re.compile(r"\b(h-?1-?b|transfer|(need|require)s? (a )?sponsor\w*)\b")
_NO_SPONSOR = re.compile(r"\b(citizen|green ?card|permanent resident|gc|no sponsor\w*)\b")
_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
}  # fmt: skip
_NOW = re.compile(
    r"\b(immediately|immediate|asap|right away|right now|now|today|tomorrow|any ?time)\b"
)
_PERIOD = re.compile(
    r"\b(\d+(?:\.\d+)?|" + "|".join(_NUMBER_WORDS) + r")\s*(?:-|to)?\s*(?:\d+\s*)?"
    r"(days?|weeks?|wks?|months?|mos?)\b"
)
_AMOUNT = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k\b)?", re.I)
_YEARLY = re.compile(r"\b(year|yr|annual\w*|salary|per annum|pa|k)\b|\d\s*k\b", re.I)
_HOURLY = re.compile(r"\b(hour\w*|hr|ph)\b|/\s*h", re.I)
_NO_SKILL = re.compile(
    r"\b(no experience|never (used|worked)|have ?n[o']?t (used|worked)|not really|none|"
    r"no exposure|zero experience)\b"
)
_YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*(years?|yrs?)\b")
_VAGUE_WORDS = 8


@dataclass(frozen=True, slots=True)
class Reading:
    value: Any
    # Ask once more (only when the answer can't be read, or a skill answer is thin).
    vague: bool
    follow_up: str | None = None
    rating: int | None = None
    evidence: str | None = None
    concern: str | None = None
    prompt_id: str | None = None
    model: str | None = None


def _lower(text: str) -> str:
    return " ".join(text.lower().replace("’", "'").split())


def yes_no(text: str) -> bool | None:
    lowered = _lower(text)
    if _NO_PROBLEM.search(lowered):
        return True
    if _UNSURE.search(lowered):
        return None
    if _STRICT_NO.search(lowered):
        return False
    if _STRICT_YES.search(lowered):
        return True
    if _NEGATION.search(lowered):
        return False
    if _AFFIRM.search(lowered):
        return True
    return None


def rate(text: str) -> dict[str, Any] | None:
    """The lowest amount named, per hour or per year: {"amount": 65.0, "unit": "hour"}."""
    amounts = []
    for match in _AMOUNT.finditer(text):
        value = float(match.group(1).replace(",", ""))
        if match.group(2):
            value *= 1_000
        if value > 0:
            amounts.append(value)
    if not amounts:
        return None
    amount = min(amounts[:2])
    if _YEARLY.search(text) or amount >= 1_000:
        unit = "year"
    elif _HOURLY.search(text) or amount < 500:
        unit = "hour"
    else:
        return None
    return {"amount": amount, "unit": unit}


def notice_weeks(text: str) -> float | None:
    lowered = _lower(text)
    match = _PERIOD.search(lowered)
    if match:
        count = _NUMBER_WORDS.get(match.group(1)) or float(match.group(1))
        unit = match.group(2)
        weeks = (
            count / 7 if unit.startswith("day") else count * 4.3 if unit.startswith("mo") else count
        )
        return round(weeks, 1)
    if _NOW.search(lowered):
        return 0.0
    return None


def _read_yes_no(kind: str, text: str) -> bool | None:
    lowered = _lower(text)
    strict = _STRICT_NO.search(lowered) or _STRICT_YES.search(lowered)
    # "I'm not a citizen, but I have a green card": the specific words decide, not "not".
    if kind == "work_auth" and not strict:
        if _NOT_AUTHORIZED.search(lowered):
            return False
        if _AUTHORIZED.search(lowered):
            return True
    if kind == "sponsorship" and not strict:
        if _NO_NEED.search(lowered) or _NO_SPONSOR.search(lowered):
            return False
        if _NEEDS_SPONSOR.search(lowered):
            return True
    value = yes_no(text)
    if value is not None:
        return value
    if kind == "interest" and "interested" in lowered:
        return True
    if kind == "location":
        if "remote only" in lowered:
            return False
        if "relocat" in lowered:
            return True
    return None


def skill_by_rules(text: str) -> tuple[int, bool]:
    """(rating 0-3, vague) for a skill answer."""
    lowered = _lower(text)
    if _NO_SKILL.search(lowered):
        return 0, False
    words = len(lowered.split())
    if words < _VAGUE_WORDS:
        return 1, True
    years = _YEARS.search(lowered)
    if (years and float(years.group(1)) >= 2) or words >= 30:
        return 3, False
    return 2, False


def follow_up_text(question: dict[str, Any], answer: str) -> str:
    kind = question["kind"]
    if kind in YES_NO_KINDS:
        text = "Sorry, I didn't quite catch that. Could you answer yes or no?"
    elif kind == "availability":
        text = "Roughly how soon could you start? For example: right away, 2 weeks, or 1 month."
    elif kind == "rate":
        text = "Could you give a number? For example: 65 an hour, or 120,000 a year."
    else:
        skill = question.get("skill") or "this"
        text = (
            f"Could you add a bit more detail: how long have you used {skill}, "
            "and what did you build with it?"
        )
    if "?" in answer:
        text = "Your recruiter will answer your questions when you talk. " + text
    return text


def read(question: dict[str, Any], answer: str, *, can_follow_up: bool) -> Reading:
    """Rules for everything but skill answers, which go to review_skill."""
    kind = question["kind"]
    value: Any
    if kind in YES_NO_KINDS:
        value = _read_yes_no(kind, answer)
    elif kind == "availability":
        value = notice_weeks(answer)
    elif kind == "rate":
        value = rate(answer)
    elif kind == "skill":
        rating, vague = skill_by_rules(answer)
        follow = follow_up_text(question, answer) if vague and can_follow_up else None
        return Reading(None, vague and can_follow_up, follow, rating)
    else:
        return Reading(" ".join(answer.split()), False)
    vague = value is None and can_follow_up
    return Reading(value, vague, follow_up_text(question, answer) if vague else None)


class AnswerReview(StructuredOutput):
    rating: int
    vague: bool
    follow_up: str
    evidence: str
    concern: str

    @field_validator("rating")
    @classmethod
    def _clamp(cls, value: int) -> int:
        return max(0, min(3, value))


def _clean(text: str, limit: int) -> str:
    return " ".join(text.split())[:limit]


def review_skill(
    question: dict[str, Any],
    answer: str,
    *,
    job_section: str,
    name_tokens: list[str],
    can_follow_up: bool,
) -> Reading:
    """The AI's review of a skill answer, checked against the answer; rules when it fails."""
    rules = read(question, answer, can_follow_up=can_follow_up)
    scrubbed = profile.scrub(answer[:MAX_ANSWER], name_tokens)
    prompt = load_prompt(PROMPT_NAME)
    user = (
        f"{job_section}\n\n<skill>{question.get('skill') or ''}</skill>\n"
        f"<question>{question['text']}</question>\n<answer>\n{scrubbed}\n</answer>"
    )
    try:
        result = get_llm().structured(
            AnswerReview,
            user,
            system=prompt,
            model=get_settings().llm_outreach_model,
            effort="low",
            max_tokens=600,
        )
    except LLMError as exc:
        logger.info("pre-screen answer read by rules: %s", type(exc).__name__)
        return rules
    output = result.output
    if not isinstance(output, AnswerReview):
        return rules
    source = SourceText(scrubbed)
    evidence = _clean(output.evidence, 200)
    grounded = bool(evidence) and source.has(evidence)
    # A rating above "thin" must quote the answer; otherwise the rules' rating stands.
    rating = output.rating if grounded or output.rating <= 1 else rules.rating
    concern = _clean(output.concern, 160)
    if not grounded or FORBIDDEN.search(concern):
        concern = ""
    vague = output.vague and can_follow_up
    follow = _clean(output.follow_up, MAX_FOLLOW_UP)
    if vague and (not follow.endswith("?") or FORBIDDEN.search(follow)):
        follow = follow_up_text(question, answer)
    return Reading(
        None,
        vague,
        follow if vague else None,
        rating,
        evidence if grounded else None,
        concern or None,
        prompt.id,
        result.model,
    )
