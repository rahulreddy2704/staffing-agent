"""The outcome of a screen, by rules from the structured answers: knockouts, the 0-100 fit
score, red flags and the recruiter's 5-line summary.

Knockouts never depend on the AI: the rate, work authorization and sponsorship answers are
read by rules (answers.py), and the thresholds are the agency's settings.
"""

from dataclasses import dataclass
from typing import Any

from app.modules.jobs.models import JobOrder
from app.modules.prescreen.agency_settings import PrescreenSettings

HOURS_PER_YEAR = 2_080
SKILL_POINTS = 35
KNOCKOUT_TEXT = {
    "rate_above_max": "Rate well above the job's max",
    "no_work_authorization": "Not authorized to work in the US",
    "needs_sponsorship": "Needs visa sponsorship",
}
_RATING_WORDS = {3: "solid on", 2: "some", 1: "thin on", 0: "no hands-on"}


@dataclass(frozen=True, slots=True)
class Pay:
    max: float | None
    unit: str  # hour or year


def pay_of(job: JobOrder) -> Pay:
    top = float(job.pay_rate_max) if job.pay_rate_max is not None else None
    if job.rate_unit is not None:
        unit = job.rate_unit.value
    else:
        unit = "year" if top is not None and top >= 1_000 else "hour"
    return Pay(top, unit)


def money(amount: float, unit: str) -> str:
    if unit == "year":
        return f"${amount:,.0f}/yr"
    return f"${amount:,.2f}".replace(".00", "") + "/hr"


def in_unit(rate: dict[str, Any], unit: str) -> float:
    amount = float(rate["amount"])
    if rate["unit"] == unit:
        return amount
    return amount * HOURS_PER_YEAR if unit == "year" else amount / HOURS_PER_YEAR


def final(answers: dict[str, Any], key: str) -> dict[str, Any] | None:
    """The answer to `key` once it's settled (not waiting on a follow-up)."""
    entry = answers.get(key)
    return entry if entry and not entry.get("pending") else None


def _value(answers: dict[str, Any], key: str) -> Any:
    entry = final(answers, key)
    return entry.get("value") if entry else None


def knockouts(answers: dict[str, Any], pay: Pay, settings: PrescreenSettings) -> list[str]:
    reasons = []
    rate = _value(answers, "rate")
    if rate and pay.max is not None:
        limit = pay.max * (1 + settings.rate_tolerance_pct / 100)
        if in_unit(rate, pay.unit) > limit:
            reasons.append("rate_above_max")
    if settings.knockout_no_work_auth and _value(answers, "work_auth") is False:
        reasons.append("no_work_authorization")
    if settings.knockout_sponsorship and _value(answers, "sponsorship") is True:
        reasons.append("needs_sponsorship")
    return reasons


def _skills(questions: list[dict[str, Any]], answers: dict[str, Any]) -> list[tuple[str, Any]]:
    """(skill, the settled answer or None) per skill question."""
    return [(q["skill"], final(answers, q["key"])) for q in questions if q["kind"] == "skill"]


def score(
    questions: list[dict[str, Any]], answers: dict[str, Any], pay: Pay, tolerance_pct: int
) -> int:
    keys = {q["key"] for q in questions}
    points = 0.0
    # A candidate who declined earns nothing for questions they were never asked.
    engaged = final(answers, "interest") is not None and _value(answers, "interest") is not False
    if engaged:
        points += 10
    if final(answers, "availability"):
        weeks = _value(answers, "availability")
        points += 5 if weeks is None else 10 if weeks <= 2 else 7 if weeks <= 4.3 else 3
    if final(answers, "rate"):
        rate = _value(answers, "rate")
        if rate is None:
            points += 8
        elif pay.max is None:
            points += 15
        else:
            wanted = in_unit(rate, pay.unit)
            near = pay.max * (1 + tolerance_pct / 100)
            points += 20 if wanted <= pay.max else 10 if wanted <= near else 0
    if final(answers, "work_auth"):
        authorized, sponsor = _value(answers, "work_auth"), _value(answers, "sponsorship")
        if authorized is True:
            points += 15 if sponsor is False else 8 if sponsor is True else 10
        elif authorized is None:
            points += 5
    if "location" not in keys:
        points += 10 if engaged else 0
    elif final(answers, "location"):
        located = _value(answers, "location")
        points += 10 if located is True else 5 if located is None else 0
    skills = _skills(questions, answers)
    if skills:
        ratings = [entry.get("rating") or 0 if entry else 0 for _, entry in skills]
        points += SKILL_POINTS * sum(ratings) / (3 * len(ratings))
    elif engaged:
        points += SKILL_POINTS / 2  # nothing to ask about; neither credit nor penalty
    return max(0, min(100, round(points)))


_UNCLEAR = {
    "interest": "Interest unclear.",
    "availability": "Start date unclear.",
    "rate": "No clear rate given.",
    "work_auth": "Work authorization unclear.",
    "sponsorship": "Sponsorship need unclear.",
    "location": "Location fit unclear.",
    "rtr": "Right to represent unclear.",
}


def red_flags(
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
    pay: Pay,
    reasons: list[str],
) -> list[str]:
    flags: list[str] = []
    for key, text in _UNCLEAR.items():
        entry = final(answers, key)
        if entry and entry.get("value") is None:
            flags.append(text)
    if _value(answers, "interest") is False:
        flags.append("No longer interested.")
    rate = _value(answers, "rate")
    if rate and pay.max is not None and in_unit(rate, pay.unit) > pay.max:
        wanted = money(in_unit(rate, pay.unit), pay.unit)
        how = "well above" if "rate_above_max" in reasons else "above"
        flags.append(f"Wants {wanted}, {how} the job's max of {money(pay.max, pay.unit)}.")
    weeks = _value(answers, "availability")
    if weeks is not None and weeks > 4.3:
        flags.append(f"Can start in about {weeks:g} weeks.")
    if _value(answers, "work_auth") is False:
        flags.append("Not authorized to work in the US.")
    if _value(answers, "sponsorship") is True:
        flags.append("Will need visa sponsorship.")
    if _value(answers, "location") is False:
        flags.append("Can't work at the job's location and won't relocate.")
    for skill, entry in _skills(questions, answers):
        if entry is None:
            continue
        if entry.get("rating") == 0:
            flags.append(f"No hands-on {skill} experience.")
        elif entry.get("rating") == 1:
            flags.append(f"Vague about {skill}.")
        if entry.get("concern"):
            flags.append(f"{skill}: {entry['concern']}")
    if _value(answers, "rtr") is False:
        flags.append("Didn't agree to the right to represent.")
    return flags


def _start(weeks: float | None) -> str:
    if weeks is None:
        return "start date unclear"
    return "can start right away" if weeks == 0 else f"can start in about {weeks:g} weeks"


def _yes_no(value: Any, yes: str, no: str, unclear: str) -> str:
    return yes if value is True else no if value is False else unclear


def summary(
    questions: list[dict[str, Any]],
    answers: dict[str, Any],
    pay: Pay,
    *,
    fit: int,
    flags: list[str],
    reasons: list[str],
) -> list[str]:
    if _value(answers, "interest") is False:
        first = "No longer interested in this role."
    else:
        first = f"Interested; {_start(_value(answers, 'availability'))}."
    rate = _value(answers, "rate")
    if not final(answers, "rate"):
        second = "Rate: not reached."
    elif rate is None:
        second = "Rate: no clear number given."
    else:
        unit = pay.unit if pay.max is not None else rate["unit"]
        second = f"Rate: wants {money(in_unit(rate, unit), unit)}"
        second += f"; the job pays up to {money(pay.max, unit)}." if pay.max is not None else "."
    parts = []
    if final(answers, "work_auth"):
        parts.append(
            _yes_no(
                _value(answers, "work_auth"),
                "Authorized to work in the US",
                "Not authorized to work in the US",
                "Work authorization unclear",
            )
        )
    if final(answers, "sponsorship"):
        parts.append(
            _yes_no(
                _value(answers, "sponsorship"),
                "needs sponsorship",
                "no sponsorship needed",
                "sponsorship unclear",
            )
        )
    if final(answers, "location"):
        parts.append(
            _yes_no(
                _value(answers, "location"),
                "fine with the location",
                "can't work at the location",
                "location unclear",
            )
        )
    third = ("; ".join(parts) + ".") if parts else "Work authorization and location: not reached."
    groups: dict[int, list[str]] = {}
    for skill, entry in _skills(questions, answers):
        if entry is not None:
            groups.setdefault(int(entry.get("rating") or 0), []).append(skill)
    if groups:
        fourth = "Skills: " + "; ".join(
            f"{_RATING_WORDS[rating]} {', '.join(groups[rating])}"
            for rating in sorted(groups, reverse=True)
        )
        fourth += "."
    elif any(q["kind"] == "skill" for q in questions):
        fourth = "Skills: not reached."
    else:
        fourth = "Skills: the job lists none to ask about."
    count = f"{len(flags)} red flag{'' if len(flags) == 1 else 's'}"
    if reasons:
        closed = ", ".join(KNOCKOUT_TEXT[reason].lower() for reason in reasons)
        fifth = f"Closed early: {closed}. Fit {fit}/100, {count}."
    elif _value(answers, "interest") is False:
        fifth = f"Closed early: not interested. Fit {fit}/100."
    else:
        rtr = _yes_no(
            _value(answers, "rtr"),
            "agreed to be represented",
            "didn't agree to be represented",
            "right to represent unclear",
        )
        fifth = f"Fit {fit}/100, {count}; {rtr}."
    return [first, second, third, fourth, fifth]
