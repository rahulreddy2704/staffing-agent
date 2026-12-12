"""Job order text -> structured requirements, via the LLM (prompt `job_parse`).

As with resumes (candidates/parsing.py), extraction is followed by grounding: every title,
client name, skill, duration, work-authorization statement and rate must appear in the job
order's text, or it's dropped and recorded. The must-have / nice-to-have split is the
model's call; a skill it puts in both lists stays a must-have.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from pydantic import field_validator

from app.ai.grounding import SourceText
from app.ai.llm import get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.modules.candidates import normalize
from app.modules.candidates.models import RateUnit
from app.modules.jobs.models import EmploymentType, RemoteType

PROMPT_NAME = "job_parse"
PARSE_EFFORT = "low"
PARSE_MAX_TOKENS = 8_000
MAX_SKILLS = 40

WorkAuthorizationValue = Literal[
    "us_citizen", "green_card", "gc_ead", "h1b", "h4_ead", "l2_ead", "opt_ead", "stem_opt_ead",
    "cpt", "tn",
]


class JobLocation(StructuredOutput):
    city: str | None
    state: str | None
    country: str | None


class JobRates(StructuredOutput):
    bill_rate: float | None
    pay_rate_min: float | None
    pay_rate_max: float | None
    rate_unit: Literal["hour", "year"] | None


class ParsedJobOrder(StructuredOutput):
    title: str | None
    client_name: str | None
    must_have_skills: list[str]
    nice_to_have_skills: list[str]
    min_years_experience: float | None
    location: JobLocation
    remote_type: Literal["onsite", "hybrid", "remote"] | None
    employment_type: Literal["contract", "contract_to_hire", "direct_hire"] | None
    duration: str | None
    start_date: str | None
    openings: int | None
    rates: JobRates
    work_authorization_allowed: list[WorkAuthorizationValue]
    work_authorization_statement: str | None
    c2c_allowed: bool | None
    interview_process: str | None

    @field_validator("start_date")
    @classmethod
    def _iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return date.fromisoformat(value.strip()[:10]).isoformat()
        except ValueError:
            return None

    @field_validator("openings")
    @classmethod
    def _openings(cls, value: int | None) -> int | None:
        return value if value is not None and 1 <= value <= 500 else None


class JobParseError(Exception):
    """The job order parsed but is unusable. Shown to the user."""


@dataclass(frozen=True, slots=True)
class JobParseResult:
    job: ParsedJobOrder
    prompt_id: str
    model: str
    dropped: list[str]


def call_llm(text: str) -> JobParseResult:
    """One LLM call. Raises the LLMError subclasses from app.ai.llm."""
    prompt = load_prompt(PROMPT_NAME)
    result = get_llm().structured(
        ParsedJobOrder,
        f"<job_order>\n{text}\n</job_order>",
        system=prompt,
        effort=PARSE_EFFORT,
        max_tokens=PARSE_MAX_TOKENS,
    )
    grounded, dropped = ground(result.output, text)
    if not grounded.title and not grounded.must_have_skills:
        raise JobParseError("This doesn't look like a job order: no title or requirements found.")
    return JobParseResult(grounded, prompt.id, result.model, dropped)


_C2C_WORDS = re.compile(r"\bc2c\b|corp[\s-]*to[\s-]*corp|\bw-?2\b|\b1099\b")


def _number_in_text(value: float, source: SourceText) -> bool:
    """A rate or count the model returned is written somewhere in the text."""
    whole = int(value)
    forms = {f"{value:g}", f"{value:.2f}", str(whole), f"{whole:,}"}
    if whole >= 1000 and whole % 1000 == 0:
        forms.add(f"{whole // 1000}k")
    return any(
        re.search(rf"(?<![\d.,]){re.escape(form)}(?![\d])", source.lowered) for form in forms
    )


def ground(parsed: ParsedJobOrder, text: str) -> tuple[ParsedJobOrder, list[str]]:
    source = SourceText(text)
    dropped: list[str] = []

    def keep(name: str, value: str | None) -> str | None:
        if value is None or source.has(value):
            return value
        dropped.append(name)
        return None

    def keep_list(name: str, values: list[str]) -> list[str]:
        kept = [value for value in values if source.has(value)]
        if len(kept) < len(values):
            dropped.append(name)
        return kept

    state = parsed.location.state
    if state:
        name = normalize.US_STATES_BY_CODE.get(state.upper(), state)
        if not (source.has_word(state) or source.has_word(name)):
            dropped.append("location.state")
            state = None

    work_auth = list(parsed.work_authorization_allowed)
    statement = parsed.work_authorization_statement
    if work_auth and not source.has(statement):
        dropped.append("work_authorization_allowed")
        work_auth, statement = [], None

    rates = parsed.rates.model_dump()
    for name in ("bill_rate", "pay_rate_min", "pay_rate_max"):
        if rates[name] is not None and not _number_in_text(rates[name], source):
            dropped.append(f"rates.{name}")
            rates[name] = None
    if all(rates[name] is None for name in ("bill_rate", "pay_rate_min", "pay_rate_max")):
        rates["rate_unit"] = None

    years = parsed.min_years_experience
    if years is not None and not _number_in_text(years, source):
        dropped.append("min_years_experience")
        years = None

    interview = parsed.interview_process
    if interview and not source.has(interview[:80]):
        dropped.append("interview_process")
        interview = None

    c2c = parsed.c2c_allowed
    if c2c is not None and not _C2C_WORDS.search(source.lowered):
        dropped.append("c2c_allowed")
        c2c = None

    grounded = parsed.model_copy(
        update={
            "title": keep("title", parsed.title),
            "client_name": keep("client_name", parsed.client_name),
            "must_have_skills": keep_list("must_have_skills", parsed.must_have_skills),
            "nice_to_have_skills": keep_list("nice_to_have_skills", parsed.nice_to_have_skills),
            "min_years_experience": years,
            "location": JobLocation(
                city=keep("location.city", parsed.location.city),
                state=state,
                country=parsed.location.country if (parsed.location.city or state) else None,
            ),
            "duration": keep("duration", parsed.duration),
            "rates": JobRates(**rates),
            "work_authorization_allowed": work_auth,
            "work_authorization_statement": statement,
            "c2c_allowed": c2c,
            "interview_process": interview,
        }
    )
    return grounded, sorted(set(dropped))


def _decimal(value: float | None, places: str = "0.01") -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(str(value)).quantize(Decimal(places))
    except InvalidOperation:
        return None


def job_fields(parsed: ParsedJobOrder) -> dict[str, Any]:
    """The job columns a parse provides (normalized)."""
    must = normalize.normalize_skills(list(parsed.must_have_skills))[:MAX_SKILLS]
    must_keys = {skill.lower() for skill in must}
    nice = [
        skill
        for skill in normalize.normalize_skills(list(parsed.nice_to_have_skills))
        if skill.lower() not in must_keys
    ][:MAX_SKILLS]
    low, high = _decimal(parsed.rates.pay_rate_min), _decimal(parsed.rates.pay_rate_max)
    if low is not None and high is not None and low > high:
        low, high = high, low
    bill = _decimal(parsed.rates.bill_rate)
    has_rate = any(value is not None for value in (bill, low, high))
    unit = parsed.rates.rate_unit
    if has_rate and unit is None:
        # Staffing rates are hourly; anything in the thousands is a salary.
        unit = "year" if max(v for v in (bill, low, high) if v is not None) >= 1000 else "hour"
    years = _decimal(parsed.min_years_experience, "0.1")
    return {
        "title": normalize.clean_text(parsed.title, 200),
        "must_have_skills": must,
        "nice_to_have_skills": nice,
        "min_years_experience": years if years is not None and years <= 70 else None,
        "city": normalize.clean_text(parsed.location.city, 100),
        "state": normalize.normalize_state(parsed.location.state),
        "country": normalize.normalize_country(parsed.location.country),
        "remote_type": RemoteType(parsed.remote_type) if parsed.remote_type else None,
        "employment_type": (
            EmploymentType(parsed.employment_type) if parsed.employment_type else None
        ),
        "duration_text": normalize.clean_text(parsed.duration, 100),
        "start_date": date.fromisoformat(parsed.start_date) if parsed.start_date else None,
        "openings": parsed.openings,
        "bill_rate": bill,
        "pay_rate_min": low,
        "pay_rate_max": high,
        "rate_unit": RateUnit(unit) if has_rate and unit else None,
        "work_auth_allowed": sorted(set(parsed.work_authorization_allowed)),
        "c2c_allowed": parsed.c2c_allowed,
        "interview_process": normalize.clean_text(parsed.interview_process, 2000),
    }
