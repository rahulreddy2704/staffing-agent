"""Reading the addresses and text of inbound email replies: the reply+<token> and
unsubscribe+<token> addresses, and the new part of a reply without its quoted history. Pure."""

import re

from app.core.config import get_settings
from app.modules.integrations.inbound_email import InboundEmail

TOKEN = r"([0-9a-f]{32})"
QUOTE_START = re.compile(r"^(On .+ wrote:|-{2,} ?Original Message|From: .+)$", re.I)


def email_token(recipients: list[str], prefix: str) -> str | None:
    domain = re.escape(get_settings().inbound_email_domain.lower())
    pattern = re.compile(rf"^{prefix}\+{TOKEN}@{domain}$")
    for recipient in recipients:
        match = pattern.match(recipient.strip().lower())
        if match:
            return match.group(1)
    return None


def is_outreach_email(email: InboundEmail) -> bool:
    return any(email_token(email.recipients, p) for p in ("reply", "unsubscribe"))


def strip_quoted(text: str) -> str:
    """The new part of an email reply, without the quoted message below it."""
    kept = []
    for line in text.splitlines():
        if QUOTE_START.match(line.strip()) or line.lstrip().startswith(">"):
            break
        kept.append(line)
    return "\n".join(kept).strip() or text.strip()
