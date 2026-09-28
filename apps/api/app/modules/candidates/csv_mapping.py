"""CSV column mapping: the fields a column can map to, suggested mappings from header names,
reading CSV text, and turning one row into normalized candidate fields. Pure functions.
"""

import csv
import io
import re
from typing import Any

from app.core.errors import DomainError
from app.modules.candidates import normalize

# Target fields a CSV column can map to: {field: (label, several columns allowed)}.
CSV_FIELDS: dict[str, tuple[str, bool]] = {
    "full_name": ("Full name", False),
    "first_name": ("First name", False),
    "last_name": ("Last name", False),
    "email": ("Email", True),
    "phone": ("Phone", True),
    "title": ("Job title", False),
    "location": ("Location (City, State)", False),
    "city": ("City", False),
    "state": ("State", False),
    "country": ("Country", False),
    "skills": ("Skills", True),
    "years_experience": ("Years of experience", False),
    "work_authorization": ("Work authorization", False),
    "rate_expectation": ("Desired rate", False),
    "availability": ("Availability", False),
    "status": ("Status", False),
    "source_detail": ("Source", False),
    "linkedin_url": ("LinkedIn URL", False),
    "last_contacted_at": ("Last contacted", False),
    "email_opt_out": ("Email opt-out", False),
    "sms_opt_in": ("SMS opt-in", False),
}

_SYNONYMS: dict[str, set[str]] = {
    "full_name": {"name", "full name", "candidate name", "candidate", "contact name"},
    "first_name": {"first name", "firstname", "first", "given name"},
    "last_name": {"last name", "lastname", "last", "surname", "family name"},
    "title": {"title", "job title", "current title", "position", "occupation", "headline"},
    "location": {"location", "city state", "city/state", "address"},
    "city": {"city", "town"},
    "state": {"state", "province", "region", "state/province"},
    "country": {"country"},
    "skills": {"skills", "skill set", "skillset", "key skills", "primary skills", "technologies"},
    "years_experience": {
        "years of experience",
        "experience",
        "yoe",
        "total experience",
        "years exp",
        "experience years",
    },
    "work_authorization": {
        "work authorization",
        "work auth",
        "visa status",
        "visa",
        "citizenship",
        "work permit",
        "authorization",
    },
    "rate_expectation": {
        "rate",
        "desired rate",
        "pay rate",
        "expected rate",
        "salary",
        "desired salary",
        "rate expectation",
    },
    "availability": {"availability", "available", "notice period", "available from"},
    "status": {"status", "candidate status"},
    "source_detail": {"source", "lead source", "candidate source", "referral source"},
    "linkedin_url": {"linkedin", "linkedin url", "linkedin profile"},
    "last_contacted_at": {
        "last contacted",
        "last contact",
        "last contact date",
        "date last contacted",
        "last activity",
    },
    "email_opt_out": {
        "email opt out",
        "email opt-out",
        "unsubscribed",
        "do not email",
        "email unsubscribed",
    },
    "sms_opt_in": {"sms opt in", "sms opt-in", "text opt in", "sms consent", "text consent"},
}


class RowError(ValueError):
    pass


def _header_key(header: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/ -]", " ", header.lower())).strip()


def suggest_mapping(headers: list[str]) -> dict[str, str | None]:
    """A best guess at each column's field; the recruiter confirms or changes it."""
    mapping: dict[str, str | None] = {}
    used: set[str] = set()
    for header in headers:
        key = _header_key(header)
        target = next((f for f, names in _SYNONYMS.items() if key in names), None)
        if target is None:
            if "email" in key or "e-mail" in key:
                target = "email_opt_out" if "opt" in key or "unsub" in key else "email"
            elif any(word in key for word in ("phone", "mobile", "cell")):
                target = "phone"
            elif "skill" in key:
                target = "skills"
        if target and not CSV_FIELDS[target][1] and target in used:
            target = None
        if target:
            used.add(target)
        mapping[header] = target
    if "full_name" in used and {"first_name", "last_name"} & used:
        mapping = {h: (None if t == "full_name" else t) for h, t in mapping.items()}
    return mapping


def decode(data: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1"), "latin-1"


def read_rows(text: str, delimiter: str) -> list[list[str]]:
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    return [row for row in reader if any(cell.strip() for cell in row)]


def sniff_delimiter(text: str) -> str:
    try:
        return csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
    except csv.Error:
        return ","


def unique_headers(raw: list[str]) -> list[str]:
    headers: list[str] = []
    for index, header in enumerate(raw, start=1):
        name = normalize.clean_text(header, 100) or f"Column {index}"
        base, n = name, 2
        while name in headers:
            name, n = f"{base} ({n})", n + 1
        headers.append(name)
    return headers


def validate_mapping(headers: list[str], mapping: dict[str, str | None]) -> dict[str, str]:
    clean: dict[str, str] = {}
    counts: dict[str, int] = {}
    for header, target in mapping.items():
        if header not in headers:
            raise DomainError(f"Unknown column: {header}")
        if not target:
            continue
        if target not in CSV_FIELDS:
            raise DomainError(f"Unknown field: {target}")
        counts[target] = counts.get(target, 0) + 1
        if counts[target] > 1 and not CSV_FIELDS[target][1]:
            raise DomainError(f"Only one column can be mapped to {CSV_FIELDS[target][0]}.")
        clean[header] = target
    targets = set(clean.values())
    if not ({"full_name", "first_name", "last_name"} & targets):
        raise DomainError(
            "Map a column to the candidate's name (full name, or first and last name)."
        )
    return clean


def row_fields(values: dict[str, list[str]]) -> dict[str, Any]:
    """Normalized candidate fields from one row ({field: [cell values]})."""

    def one(name: str) -> str | None:
        cells = [v for v in values.get(name, []) if v and v.strip()]
        return cells[0] if cells else None

    full_name = normalize.clean_text(one("full_name"), 200) or normalize.clean_text(
        " ".join(p for p in (one("first_name"), one("last_name")) if p), 200
    )
    if not full_name:
        raise RowError("Missing the candidate's name.")
    emails = normalize.normalize_emails(
        [e for cell in values.get("email", []) for e in normalize.split_list(cell)]
    )
    phones = normalize.normalize_phones(
        [p for cell in values.get("phone", []) for p in re.split(r"[;,/|]", cell)]
    )
    skills = normalize.normalize_skills(
        [s for cell in values.get("skills", []) for s in normalize.split_list(cell)]
    )
    city, state = normalize.split_location(one("location"))
    rate, unit = normalize.parse_rate(one("rate_expectation"))
    return {
        "full_name": full_name,
        "emails": emails,
        "phones": phones,
        "skills": skills,
        "title": normalize.clean_text(one("title"), 200),
        "city": normalize.clean_text(one("city"), 100) or city,
        "state": normalize.normalize_state(one("state")) or state,
        "country": normalize.normalize_country(one("country")),
        "years_experience": normalize.parse_years(one("years_experience")),
        "work_authorization": normalize.parse_work_authorization(one("work_authorization")),
        "rate_expectation": rate,
        "rate_unit": unit,
        "availability": normalize.clean_text(one("availability"), 200),
        "status": normalize.parse_status(one("status")),
        "source_detail": normalize.clean_text(one("source_detail"), 200),
        "linkedin_url": normalize.normalize_linkedin(one("linkedin_url")),
        "last_contacted_at": normalize.parse_datetime(one("last_contacted_at")),
        "email_opt_out": normalize.parse_bool(one("email_opt_out")),
        "sms_opt_in": normalize.parse_bool(one("sms_opt_in")),
    }
