"""Who posted a requirement and how to apply: vendor, contact, end client, apply method, URL.

Pure functions over the posting's text plus what its source knows (the sender of a vendor
email; the company and link of a board posting). Like the classifier, nothing is invented:
every value is copied from the text or the source.
"""

import re
from dataclasses import dataclass

from app.modules.candidates import normalize

# Mailboxes anyone can open: never a vendor's identity.
FREE_MAIL_DOMAINS = frozenset(
    {
        "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "ymail.com", "rocketmail.com",
        "outlook.com", "hotmail.com", "live.com", "msn.com", "aol.com", "icloud.com", "me.com",
        "mac.com", "protonmail.com", "proton.me", "zoho.com", "zohomail.com", "gmx.com",
        "gmx.us", "mail.com", "yandex.com", "rediffmail.com", "fastmail.com", "hey.com",
    }
)  # fmt: skip

_EMAIL = re.compile(
    r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9-]+)+"
)
_NOT_A_CONTACT = re.compile(r"^(?:no-?reply|do-?not-?reply|unsubscribe|remove|privacy|abuse)\b")
_URL = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_APPLY_WORDS = re.compile(
    r"\b(?:send|share|submit|forward|e-?mail|reach|contact|reply|revert|mail|apply)\w*\b",
    re.IGNORECASE,
)
_APPLY_URL_CONTEXT = re.compile(
    r"\b(?:apply|application|job|career|position|posting|portal|submi|requisition|req\b)", re.I
)
_URL_NOISE = re.compile(r"unsubscribe|opt-?out|linkedin\.com/in/|/privacy", re.IGNORECASE)
_PORTAL_INSTRUCTION = re.compile(
    r"\bapply\s+(?:at|on|via|here|online|through)\b"
    r"|\b(?:submit\w*|appl(?:y|ied|ications?))\b(?:\s+\w+){0,5}\s+(?:through|via|in|on)\s+"
    r"(?:the|our)\s+(?:\w+\s+)?portal\b"
    r"|\bdo(?:es)?\s+not\s+accept\s+(?:\w+\s+)?(?:resumes|submissions|profiles)\s+"
    r"(?:by|via|over|through)\s+e-?mail\b",
    re.IGNORECASE,
)

_END_CLIENT = re.compile(
    r"\b(?:end[\s-]*client|direct\s+client|end\s+customer|client(?:\s+name)?)\s*[:=]\s*"
    r"([^|;\n()]+)",
    re.IGNORECASE,
)
_UNDISCLOSED = re.compile(
    r"^(?:confidential|undisclosed|not\s+disclosed|will\s+(?:be\s+)?(?:share|disclose)\w*|"
    r"(?:to\s+be\s+)?shared?\s+later|tbd|tba|n/?a|none|direct|private|hidden|\?+|-+)\b",
    re.IGNORECASE,
)
_TITLE_LINE = re.compile(
    r"^\s*(?:job\s*title|title|position(?:\s+title)?|role)\s*[:=-]\s*(\S.*)$",
    re.IGNORECASE | re.MULTILINE,
)
_SUBJECT = re.compile(r"^\s*subject\s*:\s*(\S.*)$", re.IGNORECASE | re.MULTILINE)
_TITLE_PREFIX = re.compile(
    r"^(?:(?:re|fwd?)\s*:\s*)*(?:(?:urgent|immediate|hot|new|direct|c2c)\s+)*"
    r"(?:(?:requirement|req|need|needed|hiring|opening|position|role|job)\s*(?:for|:|-)?\s+)?",
    re.IGNORECASE,
)
_LOCATION_LINE = re.compile(
    r"^\s*(?:job\s+|work\s+)?location\s*[:=-]\s*(\S.*)$", re.IGNORECASE | re.MULTILINE
)
# "Client: Acme (name shared at interview)": the name that follows is a placeholder.
_DISCLOSED_LATER = re.compile(
    r"\b(?:shared|disclosed|revealed|provided|given)\s+(?:at|during|after|later|upon|on|once)\b",
    re.IGNORECASE,
)
_NAME_JOINERS = frozenset({"of", "and", "&", "the", "de", "for", "la", "du"})
_SIGN_OFF = re.compile(
    r"^\s*(?:thanks?(?:\s*(?:&|and)\s*regards)?|thank\s+you|regards|best(?:\s+regards)?|"
    r"warm\s+regards|kind\s+regards|sincerely|cheers)\s*[,!.]*\s*$",
    re.IGNORECASE,
)
_PERSON_NAME = re.compile(r"^[A-Z][A-Za-z'.-]+(?:\s+[A-Z][A-Za-z'.-]*){1,3}$")
_COMPANY_SUFFIX = re.compile(
    r"\b(?:inc|llc|l\.l\.c|ltd|corp|corporation|technologies|technology|solutions|systems|"
    r"consulting|consultants|services|group|software|infotech|infosystems|global|partners|"
    r"staffing|soft|labs|tech)\b\.?",
    re.IGNORECASE,
)

_JOB_TITLE = re.compile(
    r"\b(?:recruit\w*|manager|lead|specialist|executive|director|associate|coordinator|"
    r"consultant|analyst|talent|sales|hr|head|account|delivery|president|founder|ceo|vp)\b",
    re.IGNORECASE,
)

MAX_TEXT = 200


@dataclass(frozen=True, slots=True)
class PostingDetails:
    vendor_company: str | None
    vendor_domain: str | None
    contact_email: str | None
    contact_name: str | None
    end_client: str | None
    apply_method: str  # ApplyMethod value
    posting_url: str | None


def email_domain(email: str | None) -> str | None:
    """The vendor domain of an email address; None for free mail."""
    if not email or "@" not in email:
        return None
    domain = email.rsplit("@", 1)[1].lower()
    return None if domain in FREE_MAIL_DOMAINS else domain


def _emails(text: str) -> list[tuple[int, str]]:
    found = []
    for match in _EMAIL.finditer(text):
        email = normalize.normalize_email(match.group(0).rstrip("."))
        if email and not _NOT_A_CONTACT.match(email.split("@")[0]):
            found.append((match.start(), email))
    return found


def _asked_for(text: str, start: int) -> bool:
    """The address at `start` follows "send / share / email ..." on its line or the one before."""
    line = text.rfind("\n", 0, start)
    previous = text.rfind("\n", 0, line) if line > 0 else -1
    return _APPLY_WORDS.search(text[max(previous + 1, start - 160) : start]) is not None


def contact_email(text: str, sender_email: str | None) -> str | None:
    """Where resumes go: an address the text asks for them at, else the sender, else the
    last address in the text (the signature)."""
    emails = _emails(text)
    for start, email in emails:
        if _asked_for(text, start):
            return email
    sender = normalize.normalize_email(sender_email)
    if sender:
        return sender
    return emails[-1][1] if emails else None


def _signature_lines(text: str) -> list[str]:
    """The lines after the last sign-off ("Thanks & Regards,"), or the last 12 lines."""
    lines = [line.strip() for line in text.splitlines()]
    for index in range(len(lines) - 1, -1, -1):
        if _SIGN_OFF.match(lines[index]):
            return [line for line in lines[index + 1 : index + 12] if line]
    return [line for line in lines[-12:] if line]


def contact_name(
    text: str, email: str | None, sender_email: str | None, sender_name: str | None
) -> str | None:
    if sender_name and email and email == normalize.normalize_email(sender_email):
        return normalize.clean_text(sender_name, MAX_TEXT)
    for line in _signature_lines(text)[:2]:
        if (
            _PERSON_NAME.match(line)
            and not _COMPANY_SUFFIX.search(line)
            and not _JOB_TITLE.search(line)
        ):
            return normalize.clean_text(line, MAX_TEXT)
    return None


def vendor_company(text: str, company: str | None, domain: str | None) -> str | None:
    """The board's company name, else a company line in the signature, else the domain."""
    named = normalize.clean_text(company, MAX_TEXT)
    if named:
        return named
    for line in _signature_lines(text):
        # "Sr. Technical Recruiter | Nimbusly Systems Inc" -> "Nimbusly Systems Inc".
        for part in re.split(r"\s*[|,]\s*|\s+-\s+", line):
            if (
                3 <= len(part) <= 60
                and "@" not in part
                and "http" not in part.lower()
                and not re.search(r"\d{3}", part)
                and _COMPANY_SUFFIX.search(part)
                and not _JOB_TITLE.search(part)
            ):
                return normalize.clean_text(part, MAX_TEXT)
    if domain:
        label = domain.split(".")[0]
        return " ".join(part.capitalize() for part in re.split(r"[-_]", label) if part) or None
    return None


def posting_title(text: str) -> str | None:
    """The role as the posting names it: its "Job Title:" line, else the email subject's
    first part ("Sr. Java Developer - Charlotte, NC - C2C" -> "Sr. Java Developer")."""
    match = _TITLE_LINE.search(text)
    if match is None:
        match = _SUBJECT.search(text)
    if match is None:
        return None
    value = re.split(r"\s+-\s+|\s*\|+\s*|\s+::?\s+|\s+@\s+|\(", match.group(1))[0]
    value = _TITLE_PREFIX.sub("", value).strip(" .,:-*")
    return normalize.clean_text(value, MAX_TEXT) if len(value) >= 3 else None


def posting_location(text: str) -> tuple[str | None, str | None]:
    """(city, state) from the "Location:" line, when it names a US state."""
    match = _LOCATION_LINE.search(text)
    if match is None:
        return None, None
    value = re.sub(r"\([^)]*\)", " ", match.group(1))
    for part in re.split(r"\s+-\s+|\s*[|/;]\s*", value):
        part = re.sub(r"\b(?:remote|hybrid|on-?site|in office)\b", " ", part, flags=re.I)
        city, state = normalize.split_location(part.strip(" ,"))
        if state and state in normalize.US_STATES_BY_CODE:
            return city, state
    return None, None


def posting_remote_type(text: str) -> str | None:
    """The work type the "Location:" line states."""
    match = _LOCATION_LINE.search(text)
    return remote_type(match.group(1)) if match else None


def remote_type(location: str | None) -> str | None:
    """ "remote", "hybrid" or "onsite" when a location says so ("Hybrid, 3 days onsite" is
    hybrid)."""
    if not location:
        return None
    line = location.lower()
    if re.search(r"\bhybrid\b", line):
        return "hybrid"
    if re.search(r"\bremote\b", line) and not re.search(r"\bno\s+remote\b|\bnot\s+remote\b", line):
        return "remote"
    if re.search(r"\bon-?site\b|\bin[\s-]office\b", line):
        return "onsite"
    return None


def _is_description(value: str) -> bool:
    """'Federal agency', 'a leading bank': a description of the client, not its name. Names
    are capitalized ('Bank of America', 'Marrowind Insurance Group')."""
    words = value.split()
    return len(words) >= 2 and any(
        word[0].islower() and word.lower() not in _NAME_JOINERS for word in words[1:]
    )


def end_client(text: str) -> str | None:
    for match in _END_CLIENT.finditer(text):
        value = re.split(r"\s+-\s+|\s{2,}", match.group(1).strip())[0].strip(" .,:-")
        line_end = text.find("\n", match.end())
        rest = text[match.end() : line_end if line_end != -1 else len(text)]
        if (
            value
            and not _UNDISCLOSED.match(value)
            and not _is_description(value)
            and not _DISCLOSED_LATER.search(rest)
        ):
            return normalize.clean_text(value, MAX_TEXT)
    return None


def posting_url(text: str, given: str | None) -> str | None:
    """The link to apply at: the source's, else a job or apply link in the text."""
    url = normalize.clean_text(given, 2000)
    if url:
        return url
    for match in _URL.finditer(text):
        found = match.group(0).rstrip(".,;:")
        # The link's line and the one before it ("Submit through our portal:\nhttps://...").
        line_start = text.rfind("\n", 0, match.start())
        previous_start = text.rfind("\n", 0, line_start) + 1 if line_start > 0 else 0
        context = text[previous_start : match.start()] + found
        if not _URL_NOISE.search(found) and _APPLY_URL_CONTEXT.search(context):
            return found[:2000]
    return None


def apply_method(
    text: str, email: str | None, url: str | None, *, is_email: bool, easy_apply: bool
) -> str:
    """Easy Apply when the board offers it; a portal when the posting says to apply there
    (an email is then just for questions); email when resumes go to an address."""
    if easy_apply:
        return "easy_apply"
    if url and _PORTAL_INSTRUCTION.search(text):
        return "portal"
    asks_for_email = email is not None and any(
        _asked_for(text, start) for start, _ in _emails(text)
    )
    if email and (asks_for_email or is_email):
        return "email"
    if url:
        return "portal"
    return "email" if email else "unknown"


def details(
    text: str,
    *,
    sender_email: str | None = None,
    sender_name: str | None = None,
    company: str | None = None,
    given_url: str | None = None,
    easy_apply: bool = False,
) -> PostingDetails:
    email = contact_email(text, sender_email)
    domain = email_domain(email) or email_domain(sender_email)
    url = posting_url(text, given_url)
    return PostingDetails(
        vendor_company=vendor_company(text, company, domain),
        vendor_domain=domain,
        contact_email=email,
        contact_name=contact_name(text, email, sender_email, sender_name),
        end_client=end_client(text),
        apply_method=apply_method(
            text, email, url, is_email=sender_email is not None, easy_apply=easy_apply
        ),
        posting_url=url,
    )
