"""Message templates: variables, validation and rendering. No database access here.

Templates use `{{variable}}`. `{{personal_note}}` is where the AI's one-line note about the
candidate goes; it's filled at send time, or left out when personalization is off or fails.
Compliance text is added by code, never by the template or the AI: the first text in a
conversation names the agency and says how to opt out, and every email ends with the
agency's postal address and an unsubscribe link (TCPA/CTIA and CAN-SPAM).
"""

import re
from dataclasses import dataclass
from decimal import Decimal

from app.modules.outreach.models import Channel

VARIABLES = (
    "first_name",
    "job_title",
    "rate",
    "location",
    "recruiter_name",
    "agency_name",
    "personal_note",
)
PERSONAL_NOTE = "{{personal_note}}"
MAX_SMS_TEMPLATE = 480
MAX_EMAIL_TEMPLATE = 5_000
OPT_OUT_LINE = "Reply STOP to opt out."
_VAR = re.compile(r"\{\{\s*([a-zA-Z_]+)\s*\}\}")
# The template already says how to opt out ("Reply STOP to ...", "text STOP").
_STOP = re.compile(r"\b(reply|text|send|respond)( with)? stop\b", re.I)

DEFAULT_SMS = (
    "Hi {{first_name}}, this is {{recruiter_name}} with {{agency_name}}. I'm hiring for a"
    " {{job_title}} role that fits your background. {{personal_note}} Open to a quick chat?"
)
DEFAULT_EMAIL_SUBJECT = "{{job_title}} opportunity"
DEFAULT_EMAIL = (
    "Hi {{first_name}},\n\n"
    "I'm {{recruiter_name}} with {{agency_name}}. We're hiring a {{job_title}}, and your"
    " background looks like a strong fit. {{personal_note}}\n\n"
    "Would you be open to a quick call this week? Just reply to this email.\n\n"
    "Thanks,\n{{recruiter_name}}"
)


class MissingValueError(ValueError):
    """A template uses a variable this job or candidate has no value for."""

    def __init__(self, variable: str) -> None:
        super().__init__(variable)
        self.variable = variable


def variables_in(*texts: str | None) -> set[str]:
    return {m.group(1) for text in texts if text for m in _VAR.finditer(text)}


def template_problems(
    channel: Channel, subject: str | None, body: str, extra: tuple[str, ...] = ()
) -> list[str]:
    """`extra` are further variables the caller fills in (the follow-up rules' start_date)."""
    problems = []
    unknown = sorted(variables_in(subject, body) - set(VARIABLES) - set(extra))
    if unknown:
        problems.append("Unknown variables: " + ", ".join("{{" + v + "}}" for v in unknown))
    if not body.strip():
        problems.append("Write the message.")
    if channel is Channel.SMS:
        if subject:
            problems.append("Texts have no subject.")
        if len(body) > MAX_SMS_TEMPLATE:
            problems.append(f"Keep texts under {MAX_SMS_TEMPLATE} characters.")
    else:
        if not (subject or "").strip():
            problems.append("Add a subject.")
        if len(body) > MAX_EMAIL_TEMPLATE:
            problems.append(f"Keep emails under {MAX_EMAIL_TEMPLATE} characters.")
    return problems


def render(text: str, values: dict[str, str | None]) -> str:
    """Fill every variable except {{personal_note}}. Raises MissingValueError."""

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name == "personal_note":
            return PERSONAL_NOTE
        value = values.get(name)
        if not value:
            raise MissingValueError(name)
        return value

    return _VAR.sub(replace, text)


def tidy(text: str) -> str:
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\s+([.,!?])", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def fill_note(body: str, note: str | None) -> str:
    return tidy(body.replace(PERSONAL_NOTE, note or ""))


def sms_body(body: str, agency_name: str, *, first_in_thread: bool) -> str:
    """The first text in a conversation names the agency and says how to opt out."""
    if not first_in_thread:
        return body
    if agency_name.lower() not in body.lower():
        body = f"{agency_name}: {body}"
    if not _STOP.search(body):
        body = f"{body}\n{OPT_OUT_LINE}"
    return body


def email_footer(agency_name: str, postal_address: str, unsubscribe_url: str) -> str:
    return (
        f"\n\n--\n{agency_name}\n{postal_address}\n"
        f"Don't want these emails? Unsubscribe: {unsubscribe_url}"
    )


def first_name(full_name: str | None) -> str:
    words = [w for w in re.split(r"\s+", (full_name or "").strip()) if w]
    word = words[0] if words else ""
    return word[:1].upper() + word[1:] if word and word.isalpha() else word or "there"


def _money(value: Decimal, unit: str) -> str:
    return f"${value:,.0f}" if unit == "year" else f"${value:,.2f}".replace(".00", "")


def rate_text(pay_min: Decimal | None, pay_max: Decimal | None, unit: str | None) -> str | None:
    if pay_max is None or unit is None:
        return None
    suffix = "/yr" if unit == "year" else "/hr"
    if pay_min is not None and pay_min < pay_max:
        return f"{_money(pay_min, unit)}–{_money(pay_max, unit)}{suffix}"
    return f"{_money(pay_max, unit)}{suffix}"


def location_text(city: str | None, state: str | None, remote_type: str | None) -> str | None:
    if remote_type == "remote":
        return "Remote"
    place = ", ".join(part for part in (city, state) if part)
    if not place:
        return None
    return f"{place} (hybrid)" if remote_type == "hybrid" else place


@dataclass(frozen=True, slots=True)
class Rendered:
    subject: str | None
    body: str
