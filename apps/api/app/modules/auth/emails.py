"""Invite links and the invite email."""

import uuid
from html import escape

from app.core.config import get_settings
from app.core.security import derive_url_token
from app.modules.auth.models import Agency, Invite, User
from app.modules.integrations.email_sender import EmailMessage


def invite_token(invite_id: uuid.UUID, nonce: str) -> str:
    return derive_url_token("invite", str(invite_id), nonce)


def invite_url(token: str) -> str:
    return f"{get_settings().web_app_url.rstrip('/')}/invite/{token}"


def build_invite_email(
    invite: Invite, agency: Agency, inviter: User | None, url: str
) -> EmailMessage:
    who = inviter.name if inviter else "Your team"
    article = "an" if invite.role.value[0] in "aeiou" else "a"
    expires = invite.expires_at.strftime("%B %d, %Y").replace(" 0", " ")
    subject = f"{who} invited you to join {agency.name} on StaffPilot"
    text = (
        f"Hi,\n\n{who} invited you to join {agency.name} on StaffPilot as {article} "
        f"{invite.role.value}.\n\nAccept the invite: {url}\n\n"
        f"This link expires on {expires}. If you weren't expecting it, you can ignore this email.\n"
    )
    html = (
        f"<p>Hi,</p><p>{escape(who)} invited you to join <strong>{escape(agency.name)}</strong> "
        f"on StaffPilot as {article} {escape(invite.role.value)}.</p>"
        f'<p><a href="{escape(url)}">Accept the invite</a></p>'
        f"<p>This link expires on {expires}. If you weren't expecting it, "
        "you can ignore this email.</p>"
    )
    return EmailMessage(to=invite.email, subject=subject, text=text, html=html)
