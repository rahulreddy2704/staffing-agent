"""Resume text -> structured candidate data, via the LLM (prompt `resume_parse`).

Rule 6 ("never invent candidate experience") is enforced twice:
1. The prompt asks for extraction only, and the schema has no free-text fields to invent in.
2. ground() drops every extracted value that doesn't appear in the resume text: names,
   emails, phones, titles, companies, schools, certifications, skills, the summary and the
   work-authorization statement. What was dropped is recorded with the parse.

Years of experience are calculated here from the parsed work history, not asked of the model.
The schema has no protected attributes (age, date of birth, gender, photo); rule 7.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import field_validator

from app.ai.grounding import SourceText
from app.ai.llm import get_llm
from app.ai.prompts import load_prompt
from app.ai.schemas import StructuredOutput
from app.modules.candidates import normalize
from app.modules.candidates.models import WorkAuthorization

PROMPT_NAME = "resume_parse"
PARSE_EFFORT = "low"
PARSE_MAX_TOKENS = 12_000
MAX_SUMMARY_CHARS = 2_000

WorkAuthorizationValue = Literal[
    "us_citizen", "green_card", "gc_ead", "h1b", "h4_ead", "l2_ead", "opt_ead", "stem_opt_ead",
    "cpt", "tn", "other",
]  # fmt: skip
MAX_PREFERRED_LOCATIONS = 10
_PARTIAL_DATE = re.compile(r"^(\d{4})(?:-(\d{1,2}))?")


def _partial_date(value: str | None) -> str | None:
    """Keep 'YYYY-MM' / 'YYYY'; anything unreadable becomes None instead of failing the parse."""
    if value is None:
        return None
    match = _PARTIAL_DATE.match(value.strip())
    if not match:
        return None
    year = int(match.group(1))
    if not 1950 <= year <= 2100:
        return None
    if match.group(2) is None:
        return f"{year:04d}"
    month = int(match.group(2))
    return f"{year:04d}-{month:02d}" if 1 <= month <= 12 else f"{year:04d}"


def _year(value: int | None) -> int | None:
    return value if value is not None and 1950 <= value <= 2100 else None


class ParsedLocation(StructuredOutput):
    city: str | None
    state: str | None
    country: str | None


class ParsedJob(StructuredOutput):
    title: str | None
    company: str | None
    location: str | None
    start_date: str | None
    end_date: str | None
    is_current: bool

    _dates = field_validator("start_date", "end_date")(_partial_date)


class ParsedEducation(StructuredOutput):
    institution: str | None
    degree: str | None
    field_of_study: str | None
    end_year: int | None

    _year = field_validator("end_year")(_year)


class ParsedCertification(StructuredOutput):
    name: str
    issuer: str | None
    year: int | None

    _year = field_validator("year")(_year)


class ParsedResume(StructuredOutput):
    full_name: str | None
    emails: list[str]
    phones: list[str]
    linkedin_url: str | None
    current_title: str | None
    summary: str | None
    location: ParsedLocation
    work_authorization: WorkAuthorizationValue | None
    work_authorization_statement: str | None
    stated_years_experience: float | None
    skills: list[str]
    work_history: list[ParsedJob]
    education: list[ParsedEducation]
    certifications: list[ParsedCertification]
    # Location preferences (BS0), only when the resume states them, with its own words.
    relocation_ok: bool | None = None
    relocation_statement: str | None = None
    remote_only: bool | None = None
    remote_statement: str | None = None
    preferred_locations: list[str] = []


class ResumeParseError(Exception):
    """The resume parsed but is unusable (e.g. no candidate name). Shown to the user."""


@dataclass(frozen=True, slots=True)
class ParseResult:
    resume: ParsedResume
    prompt_id: str
    model: str
    dropped: list[str]


def call_llm(text: str) -> ParseResult:
    """One LLM call. Raises the LLMError subclasses from app.ai.llm."""
    prompt = load_prompt(PROMPT_NAME)
    result = get_llm().structured(
        ParsedResume,
        f"<resume>\n{text}\n</resume>",
        system=prompt,
        effort=PARSE_EFFORT,
        max_tokens=PARSE_MAX_TOKENS,
    )
    grounded, dropped = ground(result.output, text)
    if not grounded.full_name:
        raise ResumeParseError("Couldn't find the candidate's name in this resume.")
    return ParseResult(grounded, prompt.id, result.model, dropped)


# --- Grounding -------------------------------------------------------------------------------


_PHONE_LIKE = re.compile(r"\+?\d[\d\s().\-]{7,}\d")


class _Source(SourceText):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.phones = {p for m in _PHONE_LIKE.findall(text) if (p := normalize.normalize_phone(m))}


def ground(parsed: ParsedResume, text: str) -> tuple[ParsedResume, list[str]]:
    source = _Source(text)
    dropped: list[str] = []

    def keep(field: str, value: str | None) -> str | None:
        if value is None or source.has(value):
            return value
        dropped.append(field)
        return None

    full_name = parsed.full_name
    if full_name and not all(source.has(token) for token in normalize.name_tokens(full_name)):
        dropped.append("full_name")
        full_name = None

    emails = [email for email in parsed.emails if source.has(email)]
    phones = [p for p in parsed.phones if normalize.normalize_phone(p) in source.phones]
    if len(emails) < len(parsed.emails):
        dropped.append("emails")
    if len(phones) < len(parsed.phones):
        dropped.append("phones")
    linkedin = parsed.linkedin_url
    if linkedin:
        slug = (normalize.normalize_linkedin(linkedin) or "").rsplit("/", 1)[-1]
        if not slug or not source.has(slug):
            dropped.append("linkedin_url")
            linkedin = None

    summary = parsed.summary
    if summary and not source.has(summary[:80]):
        dropped.append("summary")
        summary = None

    state = parsed.location.state
    if state:
        state_name = normalize.US_STATES_BY_CODE.get(state.upper(), state)
        if not (source.has_word(state) or source.has_word(state_name)):
            dropped.append("location.state")
            state = None
    location = ParsedLocation(
        city=keep("location.city", parsed.location.city),
        state=state,
        country=parsed.location.country if (parsed.location.city or state) else None,
    )

    work_auth = parsed.work_authorization
    statement = parsed.work_authorization_statement
    if work_auth and not source.has(statement):
        dropped.append("work_authorization")
        work_auth, statement = None, None

    relocation, relocation_statement = parsed.relocation_ok, parsed.relocation_statement
    if relocation is not None and not source.has(relocation_statement):
        dropped.append("relocation_ok")
        relocation, relocation_statement = None, None
    remote, remote_statement = parsed.remote_only, parsed.remote_statement
    if remote is not None and not source.has(remote_statement):
        dropped.append("remote_only")
        remote, remote_statement = None, None
    preferred = [
        place
        for place in parsed.preferred_locations[:MAX_PREFERRED_LOCATIONS]
        if keep("preferred_locations", place)
    ]

    jobs = []
    for job in parsed.work_history:
        title, company = (
            keep("work_history.title", job.title),
            keep("work_history.company", job.company),
        )
        if title or company:
            jobs.append(job.model_copy(update={"title": title, "company": company}))
    education = []
    for entry in parsed.education:
        institution = keep("education.institution", entry.institution)
        degree = keep("education.degree", entry.degree)
        if institution or degree:
            education.append(
                entry.model_copy(
                    update={
                        "institution": institution,
                        "degree": degree,
                        "field_of_study": keep("education.field_of_study", entry.field_of_study),
                    }
                )
            )
    certifications = [
        cert.model_copy(update={"issuer": keep("certifications.issuer", cert.issuer)})
        for cert in parsed.certifications
        if keep("certifications.name", cert.name)
    ]
    skills = [skill for skill in parsed.skills if keep("skills", skill)]

    grounded = parsed.model_copy(
        update={
            "full_name": full_name,
            "emails": emails,
            "phones": phones,
            "linkedin_url": linkedin,
            "current_title": keep("current_title", parsed.current_title),
            "summary": summary,
            "location": location,
            "work_authorization": work_auth,
            "work_authorization_statement": statement,
            "relocation_ok": relocation,
            "relocation_statement": relocation_statement,
            "remote_only": remote,
            "remote_statement": remote_statement,
            "preferred_locations": preferred,
            "skills": skills,
            "work_history": jobs,
            "education": education,
            "certifications": certifications,
        }
    )
    return grounded, sorted(set(dropped))


# --- Derived fields --------------------------------------------------------------------------


def _month_index(value: str | None) -> int | None:
    """Months since year 0. A year without a month counts as mid-year (July)."""
    if value is None:
        return None
    year, _, month = value.partition("-")
    return int(year) * 12 + (int(month) if month else 7) - 1


def years_of_experience(jobs: list[ParsedJob], today: date) -> Decimal | None:
    """Total time across dated roles, with overlapping roles counted once."""
    now = today.year * 12 + today.month - 1
    intervals = []
    for job in jobs:
        start = _month_index(job.start_date)
        end = now if job.is_current else _month_index(job.end_date)
        if start is None or end is None:
            continue
        start, end = min(start, now), min(end, now)
        if end >= start:
            intervals.append((start, end))
    if not intervals:
        return None
    intervals.sort()
    total, (cur_start, cur_end) = 0, intervals[0]
    for start, end in intervals[1:]:
        if start <= cur_end + 1:
            cur_end = max(cur_end, end)
        else:
            total += cur_end - cur_start + 1
            cur_start, cur_end = start, end
    total += cur_end - cur_start + 1
    return (Decimal(total) / 12).quantize(Decimal("0.1"))


def candidate_fields(parsed: ParsedResume, today: date) -> dict[str, Any]:
    """The candidate columns a parse provides (already normalized)."""
    years = years_of_experience(parsed.work_history, today)
    if years is None and parsed.stated_years_experience is not None:
        years = normalize.parse_years(parsed.stated_years_experience)
    full_name = normalize.clean_text(parsed.full_name, 200) or ""
    return {
        "full_name": full_name,
        "name_key": normalize.name_key(full_name),
        "emails": normalize.normalize_emails(list(parsed.emails)),
        "phones": normalize.normalize_phones(list(parsed.phones)),
        "linkedin_url": normalize.normalize_linkedin(parsed.linkedin_url),
        "title": normalize.clean_text(parsed.current_title, 200),
        "summary": normalize.clean_text(parsed.summary, MAX_SUMMARY_CHARS),
        "city": normalize.clean_text(parsed.location.city, 100),
        "state": normalize.normalize_state(parsed.location.state),
        "country": normalize.normalize_country(parsed.location.country),
        "work_authorization": (
            WorkAuthorization(parsed.work_authorization) if parsed.work_authorization else None
        ),
        "skills": normalize.normalize_skills(list(parsed.skills)),
        "years_experience": years,
        "relocation_ok": parsed.relocation_ok,
        # Only a stated "remote only" is recorded; silence leaves the field as it is.
        "remote_only": True if parsed.remote_only else None,
        "preferred_locations": normalize.unique(
            [place for place in map(normalize.clean_text, parsed.preferred_locations) if place]
        ),
    }


def employer_keys(parsed_json: dict[str, Any] | None) -> set[str]:
    """Normalized company names from a stored parse, for fuzzy duplicate checks."""
    if not parsed_json:
        return set()
    keys = set()
    for job in parsed_json.get("work_history") or []:
        company = job.get("company") if isinstance(job, dict) else None
        if company and (key := normalize.company_key(company)):
            keys.add(key)
    return keys
