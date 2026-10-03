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
_NOT_AUTHORIZED = re.compile(
    r"\b(not|n't|never been) (legally )?authori[sz]ed\b|\bno (work )?(permit|authori[sz]ation)\b"
)
# Being a non-citizen says nothing about authorization either way.
_NOT_CITIZEN = re.compile(r"\bnot an? (us |u\.s\. )?citizen\b")
_AUTHORIZED = re.compile(
    r"\b(citizen|green ?card|permanent resident|gc|ead|h-?1-?b|opt|tn|authori[sz]ed)\b"
)
_SPONSOR_WORD = re.compile(r"\bsponsor\w*|\bh-?1-?b\b|\btransfer\b")
_NO_NEED = re.compile(
    r"\b(do ?n[o']?t|wo ?n[o']?t|will not|never|no|not) (need|require)\w*( (a|any|visa))?"
    r"( sponsor\w*)?|\bwithout (a |any )?(visa )?sponsor\w*|\bno (visa )?sponsor\w*( needed)?"
    r"|\b(citizen|green ?card|permanent resident|gc)\b"
)
_NEEDS_SPONSOR = re.compile(r"\b(need|require)s?( a| visa)* sponsor\w*|\bh-?1-?b\b|\btransfer\b")
# Longer answers are read for their specific words only; a leading yes/no may not decide.
_FIRM_WORDS = 8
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
_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_AMOUNT = re.compile(
    # Spaces before "k" are only consumed with it, so a unit after them can still match.
    rf"\$?(?P<low>{_NUM})(?:\s*(?P<k>k\b))?"
    rf"(?:\s*(?:-|–|to)\s*\$?(?:{_NUM})(?:\s*(?P<k2>k\b))?)?"
    r"(?:(?:\s*/\s*|\s+(?:an?|per|each)\s+)(?P<unit>hour|hr|h|day|week|wk|month|mo|year|yr|annum)\b"
    r"|\s*(?P<unit2>hourly|daily|weekly|monthly|annually|hr|hour)\b"
    r"|\s*\+?\s*(?P<duration>years?|yrs?|weeks?|wks?|months?|mos?|days?)\b)?"
)
_PAY_UNITS = {
    "h": "hour", "hr": "hour", "hour": "hour", "hourly": "hour", "day": "day", "daily": "day",
    "week": "week", "wk": "week", "weekly": "week", "month": "month", "mo": "month",
    "monthly": "month", "year": "year", "yr": "year", "annum": "year", "annually": "year",
}  # fmt: skip
# Per hour for hour, day and week (8 hours a day, 40 a week); per year for month and year.
_TO_BASE = {"hour": 1.0, "day": 1 / 8, "week": 1 / 40, "month": 12.0, "year": 1.0}
_YEARLY_WORD = re.compile(r"\b(salary|annual\w*|per annum|a year|per year)\b")
_HOURLY_WORD = re.compile(r"\b(hourly|an hour|per hour)\b")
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


def _number(raw: str) -> float:
    return float(raw.replace(",", ""))


def rate(text: str) -> dict[str, Any] | None:
    """The pay asked for, per hour or per year: {"amount": 65.0, "unit": "hour"}.

    The amount must be the one next to a pay unit ("65 an hour", "120k", "8,000 a month"),
    or the only number that isn't a duration ("2 weeks", "5 years"). Anything else is
    ambiguous and returns None: asked again, then left unclear, never a knockout.
    """
    lowered = _lower(text)
    priced: list[tuple[float, str]] = []
    bare: list[tuple[float, bool]] = []
    for match in _AMOUNT.finditer(lowered):
        thousands = bool(match.group("k") or match.group("k2"))  # "50-60k" is 50k to 60k
        amount = _number(match.group("low")) * (1_000 if thousands else 1)
        if amount <= 0:
            continue
        unit = match.group("unit") or match.group("unit2")
        if unit:
            per = _PAY_UNITS[unit]
            amount = round(amount * _TO_BASE[per], 2)
            priced.append((amount, "hour" if per in ("hour", "day", "week") else "year"))
        elif not match.group("duration"):
            bare.append((amount, thousands))
    if priced:  # the first amount named with a pay unit
        return {"amount": priced[0][0], "unit": priced[0][1]}
    if len(bare) != 1:
        return None
    amount, thousands = bare[0]
    if thousands or amount >= 1_000 or _YEARLY_WORD.search(lowered):
        return {"amount": amount, "unit": "year"}
    if amount < 500 or _HOURLY_WORD.search(lowered):
        return {"amount": amount, "unit": "hour"}
    return None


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


def _strict(lowered: str) -> bool | None:
    if _STRICT_NO.search(lowered):
        return False
    if _STRICT_YES.search(lowered):
        return True
    return None


def _agree(specific: bool | None, strict: bool | None, lowered: str) -> bool | None:
    """These answers can knock out, so only a clear reading counts; anything else is unclear
    (asked again, then flagged for the recruiter), never the loose phrase rules."""
    if _UNSURE.search(lowered):
        return None
    if specific is not None:
        return None if strict is not None and strict is not specific else specific
    return strict if len(lowered.split()) <= _FIRM_WORDS else None


def _work_auth(lowered: str) -> bool | None:
    rest = _NOT_CITIZEN.sub(" ", lowered)
    if _SPONSOR_WORD.search(rest) and not _NOT_AUTHORIZED.search(rest):
        return None  # about sponsorship, not authorization
    negative = _NOT_AUTHORIZED.search(rest) is not None
    positive = _AUTHORIZED.search(_NOT_AUTHORIZED.sub(" ", rest)) is not None
    specific = None if negative == positive else negative is False
    return _agree(specific, _strict(lowered), lowered)


def _sponsorship(lowered: str) -> bool | None:
    rest = _NOT_CITIZEN.sub(" ", lowered)
    no_need = _NO_NEED.search(rest) is not None
    needs = _NEEDS_SPONSOR.search(_NO_NEED.sub(" ", rest)) is not None
    specific = None if no_need == needs else needs
    if specific is None and "authori" in rest:
        return None  # authorized today says nothing about sponsorship later
    return _agree(specific, _strict(lowered), lowered)


def _read_yes_no(kind: str, text: str) -> bool | None:
    lowered = _lower(text)
    if kind == "work_auth":
        return _work_auth(lowered)
    if kind == "sponsorship":
        return _sponsorship(lowered)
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


def capped(rating: int | None, skill: str | None, answer: str) -> int | None:
    """ "Solid" needs the answer to name the skill: filler words alone ("lots of years, very
    experienced") can't earn it, from the rules or the AI."""
    if rating is None or rating < 3 or not skill or SourceText(answer).has(skill):
        return rating
    return 2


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
        rating = capped(rating, question.get("skill"), answer)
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
    rating = capped(rating, question.get("skill"), answer)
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
