"""Normalization of candidate data from resumes, CSV files and edits. Pure functions, no I/O.

Everything that is compared for duplicates (emails, phones, LinkedIn URLs, names) goes through
here first, so "Jane.Doe@Example.com" and "jane.doe@example.com" are the same person.
"""

import re
import unicodedata
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from app.modules.candidates.models import CandidateStatus, RateUnit, WorkAuthorization

_EMAIL = re.compile(
    r"^[^@\s<>(),;:\"\[\]]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9-]+)+$"
)
_PHONE_EXTENSION = re.compile(r"\s*(?:x|ext\.?|extension|#)\s*\d+\s*$", re.IGNORECASE)
_LINKEDIN = re.compile(
    r"^(?:[a-z]{2,3}\.)?linkedin\.com/(in|pub)/([A-Za-z0-9\-_%.]+)", re.IGNORECASE
)
_NAME_NOISE = re.compile(r"[^a-z0-9\s'-]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f‪-‮⁦-⁩]")
_SPLIT_LIST = re.compile(r"\s*[,;|\n•]\s*")
_NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "phd", "md", "rn", "mba", "pe", "cpa", "pmp"}

MAX_SKILLS = 100
MAX_SKILL_LENGTH = 100


def clean_text(value: object, max_length: int | None = None) -> str | None:
    """Strip control characters and surrounding space; None for empty values."""
    if value is None:
        return None
    text = _CONTROL.sub("", str(value)).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None
    return text[:max_length] if max_length else text


def ascii_fold(value: str) -> str:
    """'José Hernández' -> 'Jose Hernandez'."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def normalize_email(value: object) -> str | None:
    text = clean_text(value)
    if text is None:
        return None
    text = text.removeprefix("mailto:").strip().lower()
    if len(text) > 320 or not _EMAIL.match(text):
        return None
    return text


def normalize_phone(value: object) -> str | None:
    """E.164 (+15125550142). A bare 10-digit number is taken as US/Canada."""
    text = clean_text(value)
    if text is None:
        return None
    text = _PHONE_EXTENSION.sub("", text)
    international = text.startswith("+") or text.startswith("00")
    digits = re.sub(r"\D", "", text)
    if text.startswith("00"):
        digits = digits[2:]
    if not international:
        if len(digits) == 10:
            return f"+1{digits}"
        if len(digits) == 11 and digits.startswith("1"):
            return f"+{digits}"
        return None
    if 8 <= len(digits) <= 15:
        return f"+{digits}"
    return None


def normalize_linkedin(value: object) -> str | None:
    """'https://www.linkedin.com/in/Jane-Doe/?utm=x' -> 'linkedin.com/in/jane-doe'."""
    text = clean_text(value)
    if text is None:
        return None
    text = re.sub(r"^https?://", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^www\.", "", text, flags=re.IGNORECASE)
    match = _LINKEDIN.match(text)
    if not match:
        return None
    return f"linkedin.com/{match.group(1).lower()}/{match.group(2).lower().rstrip('.')}"[:300]


def unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def normalize_emails(values: list[object]) -> list[str]:
    return unique([email for value in values if (email := normalize_email(value))])


def normalize_phones(values: list[object]) -> list[str]:
    return unique([phone for value in values if (phone := normalize_phone(value))])


def name_tokens(full_name: str) -> list[str]:
    """Lowercase ASCII tokens without suffixes (Jr., PhD) or single-letter initials."""
    text = ascii_fold(full_name).lower().replace(".", " ")
    if "," in text:
        # "Smith, John A." -> "John A. Smith" (unless the comma only precedes a suffix)
        head, _, tail = text.partition(",")
        tail_tokens = tail.split()
        if tail_tokens and not all(token.strip() in _NAME_SUFFIXES for token in tail_tokens):
            text = f"{tail} {head}"
        else:
            text = head
    text = _NAME_NOISE.sub(" ", text)
    tokens = [token.strip("'-") for token in text.split()]
    return [token for token in tokens if len(token) > 1 and token not in _NAME_SUFFIXES]


def name_key(full_name: str) -> str:
    """Surname first, so duplicates can be looked up by surname: 'John A. Smith' -> 'smith john'."""
    tokens = name_tokens(full_name)
    if not tokens:
        return ascii_fold(full_name).lower().strip()[:200]
    return " ".join([tokens[-1], *tokens[:-1]])[:200]


def normalize_skills(values: list[object]) -> list[str]:
    """Trimmed, de-duplicated case-insensitively, first spelling wins."""
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        skill = clean_text(value, MAX_SKILL_LENGTH)
        if skill is None or skill.lower() in seen:
            continue
        seen.add(skill.lower())
        result.append(skill)
        if len(result) >= MAX_SKILLS:
            break
    return result


def split_list(value: object) -> list[str]:
    """'Python, SQL; AWS | Docker' -> ['Python', 'SQL', 'AWS', 'Docker']."""
    text = clean_text(value)
    if text is None:
        return []
    return [part for part in _SPLIT_LIST.split(text) if part]


_WORK_AUTH_ALIASES: list[tuple[str, WorkAuthorization]] = [
    # Most specific first: "gc ead" before "gc", "h4 ead" before "h1b".
    (r"\b(gc|green card)[\s-]*ead\b", WorkAuthorization.GC_EAD),
    (r"\bh[\s-]?4[\s-]*ead\b", WorkAuthorization.H4_EAD),
    (r"\bl[\s-]?2[\s-]*ead\b", WorkAuthorization.L2_EAD),
    (r"\b(opt|stem[\s-]*opt)\b", WorkAuthorization.OPT_EAD),
    (r"\bcpt\b", WorkAuthorization.CPT),
    (r"\bh[\s-]?1[\s-]?b?\b", WorkAuthorization.H1B),
    (r"\btn\b", WorkAuthorization.TN),
    (r"\b(green card|permanent resident|gc|lpr)\b", WorkAuthorization.GREEN_CARD),
    (r"\b(us citizen|u\.s\. citizen|usc|citizen)\b", WorkAuthorization.US_CITIZEN),
]


def parse_work_authorization(value: object) -> WorkAuthorization | None:
    text = clean_text(value)
    if text is None:
        return None
    lowered = text.lower().replace("_", " ")
    try:
        return WorkAuthorization(lowered.replace(" ", "_"))
    except ValueError:
        pass
    for pattern, auth in _WORK_AUTH_ALIASES:
        if re.search(pattern, lowered):
            return auth
    return WorkAuthorization.OTHER if lowered not in {"n/a", "na", "none", "unknown", "-"} else None


_STATUS_ALIASES = {
    "active": CandidateStatus.ACTIVE,
    "available": CandidateStatus.ACTIVE,
    "new lead": CandidateStatus.ACTIVE,
    "placed": CandidateStatus.PLACED,
    "working": CandidateStatus.PLACED,
    "on assignment": CandidateStatus.PLACED,
    "inactive": CandidateStatus.INACTIVE,
    "unavailable": CandidateStatus.INACTIVE,
    "archived": CandidateStatus.INACTIVE,
    "do not use": CandidateStatus.DO_NOT_USE,
    "do_not_use": CandidateStatus.DO_NOT_USE,
    "dnu": CandidateStatus.DO_NOT_USE,
    "blacklisted": CandidateStatus.DO_NOT_USE,
}


def parse_status(value: object) -> CandidateStatus | None:
    text = clean_text(value)
    return _STATUS_ALIASES.get(text.lower()) if text else None


US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT",
    "virginia": "VA", "washington": "WA", "west virginia": "WV", "wisconsin": "WI",
    "wyoming": "WY", "puerto rico": "PR",
}  # fmt: skip
US_STATES_BY_CODE = {code: name for name, code in US_STATES.items()}
_STATE_CODES = set(US_STATES_BY_CODE)
_US_NAMES = {"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america", "america"}


def normalize_state(value: object) -> str | None:
    """US state names become their two-letter code; anything else is kept as written."""
    text = clean_text(value, 100)
    if text is None:
        return None
    upper = text.upper().replace(".", "")
    if upper in _STATE_CODES:
        return upper
    return US_STATES.get(text.lower(), text)


def normalize_country(value: object) -> str | None:
    text = clean_text(value, 100)
    if text is None:
        return None
    return "US" if text.lower() in _US_NAMES else text


def split_location(value: object) -> tuple[str | None, str | None]:
    """'Austin, TX' -> ('Austin', 'TX'); 'Texas' -> (None, 'TX')."""
    text = clean_text(value)
    if text is None:
        return None, None
    parts = [part.strip() for part in text.split(",") if part.strip()]
    if len(parts) >= 2:
        return clean_text(parts[0], 100), normalize_state(parts[1])
    state = normalize_state(parts[0])
    if state in _STATE_CODES:
        return None, state
    return clean_text(parts[0], 100), None


_TRUE = {"true", "yes", "y", "1", "t", "x", "opted in", "opt in", "subscribed"}
_FALSE = {"false", "no", "n", "0", "f", "opted out", "opt out", "unsubscribed"}


def parse_bool(value: object) -> bool | None:
    text = clean_text(value)
    if text is None:
        return None
    lowered = text.lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    return None


def parse_rate(value: object) -> tuple[Decimal | None, RateUnit | None]:
    """'$65/hr' -> (65, hour); '120k' -> (120000, year); '95,000' -> (95000, year)."""
    text = clean_text(value)
    if text is None:
        return None, None
    lowered = text.lower().replace(",", "").replace("$", "").replace("usd", "")
    match = re.search(r"(\d+(?:\.\d+)?)\s*(k)?", lowered)
    if not match:
        return None, None
    try:
        amount = Decimal(match.group(1))
    except InvalidOperation:
        return None, None
    if match.group(2):
        amount *= 1000
    if re.search(r"/\s*(hr|hour|h)\b|\bper hour\b|\bhourly\b", lowered):
        unit = RateUnit.HOUR
    elif re.search(r"/\s*(yr|year|annum)\b|\bper year\b|\bannual|\bsalary\b", lowered):
        unit = RateUnit.YEAR
    else:
        # Staffing rates are hourly; anything in the thousands is a salary.
        unit = RateUnit.YEAR if amount >= 1000 else RateUnit.HOUR
    if amount < 0 or amount >= Decimal("100000000"):
        return None, None
    return amount.quantize(Decimal("0.01")), unit


_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%d %b %Y", "%b %d %Y", "%B %d %Y")


def parse_datetime(value: object) -> datetime | None:
    """A date from a CSV cell, as midnight UTC. US month-first order for slashed dates."""
    text = clean_text(value)
    if text is None:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except ValueError:
        pass
    cleaned = text.replace(",", "")
    for fmt in _DATE_FORMATS:
        try:
            day = datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
        if date(1990, 1, 1) <= day <= date(2100, 1, 1):
            return datetime(day.year, day.month, day.day, tzinfo=UTC)
    return None


def parse_years(value: object) -> Decimal | None:
    text = clean_text(value)
    if text is None:
        return None
    match = re.search(r"\d+(?:\.\d+)?", text)
    if not match:
        return None
    years = Decimal(match.group(0))
    return years.quantize(Decimal("0.1")) if years <= 70 else None


def company_key(value: str) -> str:
    """'Contoso Systems, Inc.' -> 'contososystems', for comparing employers."""
    text = ascii_fold(value).lower()
    text = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|plc|group)\b\.?", "", text)
    return re.sub(r"[^a-z0-9]", "", text)
