"""The Chrome extension's side of applying (BS5): its tokens, and the prepared submissions it
fills application forms from. No HTTP here.

The extension never submits a form (rule 15). It fills known fields, attaches the resume and
waits; the recruiter clicks the site's Submit, then confirms in the extension, which calls
mark_applied() here (rule 18 is checked there, as on every path that sends).
"""

import hashlib
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import Select, select, update

from app.core.errors import DomainError, NotFoundError
from app.core.tenancy import TenantContext
from app.events.activity import log_activity
from app.modules.candidates.models import Candidate, WorkAuthorization
from app.modules.extension.models import ExtensionToken
from app.modules.submissions import prepared
from app.modules.submissions import service as submissions
from app.modules.submissions.emails import work_auth_label
from app.modules.submissions.models import AppliedVia, Submission, SubmissionStatus
from app.modules.submissions.requirement import safe_url

TOKEN_PREFIX = "spx_"
TOKEN_TTL = timedelta(days=30)  # short: the token sits in chrome.storage.local
MAX_ACTIVE_TOKENS = 10
# last_used_at is bookkeeping, not an action: written at most this often, and not logged.
TOUCH_EVERY = timedelta(minutes=10)
MAX_PREPARED = 20

_NEEDS_SPONSORSHIP = {
    WorkAuthorization.US_CITIZEN: False,
    WorkAuthorization.GREEN_CARD: False,
    WorkAuthorization.GC_EAD: False,
    WorkAuthorization.H1B: True,
    WorkAuthorization.OPT_EAD: True,
    WorkAuthorization.STEM_OPT_EAD: True,
    WorkAuthorization.CPT: True,
}
# A posting's id in its link: a UUID (Dice), a long number (Greenhouse, LinkedIn) or Indeed's
# 16-character hex job key.
_POSTING_ID = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16}|\d{5,}", re.I
)
_ID_PARAMS = ("gh_jid", "jk", "jobid", "job_id", "currentjobid")


def _now() -> datetime:
    return datetime.now(UTC)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# --- Tokens (the portal's settings page) ------------------------------------------------------


def _active(user_id: uuid.UUID) -> Select[tuple[ExtensionToken]]:
    return select(ExtensionToken).where(
        ExtensionToken.user_id == user_id,
        ExtensionToken.revoked_at.is_(None),
        ExtensionToken.expires_at > _now(),
    )


def list_tokens(tenant: TenantContext) -> list[ExtensionToken]:
    return list(
        tenant.db.scalars(_active(tenant.user_id).order_by(ExtensionToken.created_at.desc()))
    )


def create_token(tenant: TenantContext, label: str) -> tuple[ExtensionToken, str]:
    """A new token for the signed-in user. The raw value is returned once and never stored."""
    db = tenant.db
    if len(list_tokens(tenant)) >= MAX_ACTIVE_TOKENS:
        raise DomainError("You have too many extension tokens. Revoke one you no longer use.")
    raw = TOKEN_PREFIX + secrets.token_urlsafe(32)
    token = ExtensionToken(
        user_id=tenant.user_id,
        label=label,
        token_hash=hash_token(raw),
        token_prefix=raw[:8],
        expires_at=_now() + TOKEN_TTL,
    )
    db.add(token)
    db.flush()
    log_activity(
        db,
        actor=tenant.actor,
        action="extension_token.created",
        entity_type="extension_token",
        entity_id=token.id,
        metadata={"label": label},
    )
    db.commit()
    return token, raw


def revoke_token(tenant: TenantContext, token_id: uuid.UUID) -> None:
    db = tenant.db
    token = db.scalar(
        select(ExtensionToken).where(
            ExtensionToken.id == token_id, ExtensionToken.user_id == tenant.user_id
        )
    )
    if token is None:
        raise NotFoundError("Token not found.")
    if token.revoked_at is not None:
        return
    token.revoked_at = _now()
    log_activity(
        db,
        actor=tenant.actor,
        action="extension_token.revoked",
        entity_type="extension_token",
        entity_id=token.id,
        metadata={"label": token.label},
    )
    db.commit()


def touch(tenant: TenantContext, token_id: uuid.UUID) -> None:
    """Record that the token was used (at most every TOUCH_EVERY)."""
    now = _now()
    tenant.db.execute(
        update(ExtensionToken)
        .where(
            ExtensionToken.id == token_id,
            (ExtensionToken.last_used_at.is_(None))
            | (ExtensionToken.last_used_at < now - TOUCH_EVERY),
        )
        .values(last_used_at=now)
    )
    tenant.db.commit()


# --- Prepared submissions (what the extension fills forms from) -------------------------------


def posting_key(url: str | None) -> str | None:
    """A link reduced to "site|posting id", so the job page and its apply page compare equal
    (dice.com/job-detail/<id> and dice.com/job-applications/<id>/wizard)."""
    url = safe_url(url)
    if url is None:
        return None
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    params = {key.lower(): value for key, value in parse_qsl(parts.query)}
    if "gh_jid" in params or host.endswith("greenhouse.io"):
        found = params.get("gh_jid") or next(iter(_POSTING_ID.findall(parts.path)[-1:]), None)
        if found:
            return f"greenhouse|{found}"
    site = ".".join(host.split(".")[-2:])
    ids = _POSTING_ID.findall(parts.path) or [params[key] for key in _ID_PARAMS if key in params]
    if ids:
        return f"{site}|{ids[-1].lower()}"
    return f"{host}{parts.path.rstrip('/').lower()}"


@dataclass
class Prepared:
    submission: Submission
    matches_page: bool
    resume: prepared.ResumeInfo | None


def requires_sponsorship(candidate: Candidate) -> bool | None:
    value = candidate.work_authorization
    return _NEEDS_SPONSORSHIP.get(WorkAuthorization(value)) if value else None


def visa_label(candidate: Candidate) -> str | None:
    return work_auth_label(candidate.work_authorization)


def prepared_submissions(tenant: TenantContext, page_url: str | None) -> list[Prepared]:
    """The user's ready submissions, the ones for the page they're on first."""
    db = tenant.db
    rows = list(
        db.scalars(
            select(Submission)
            .where(
                Submission.created_by_user_id == tenant.user_id,
                Submission.status == SubmissionStatus.READY,
            )
            .options(*submissions.load_options())
            .order_by(Submission.updated_at.desc(), Submission.id)
            .limit(MAX_PREPARED)
        )
    )
    page = posting_key(page_url)
    items = [
        Prepared(
            submission=row,
            matches_page=page is not None and posting_key(row.posting_url) == page,
            resume=prepared.resume_summary(
                db, candidate_id=row.candidate_id, tailored_resume_id=row.tailored_resume_id
            ),
        )
        for row in rows
    ]
    return sorted(items, key=lambda item: not item.matches_page)


def _own_ready(tenant: TenantContext, submission_id: uuid.UUID) -> Submission:
    submission = submissions.get(tenant.db, submission_id)
    if submission.created_by_user_id != tenant.user_id:
        raise NotFoundError("Submission not found.")
    return submission


def resume_file(tenant: TenantContext, submission_id: uuid.UUID) -> prepared.ResumeFile:
    submission = _own_ready(tenant, submission_id)
    return submissions.resume_for(tenant.db, submission.id)


def mark_applied(tenant: TenantContext, submission_id: uuid.UUID) -> Submission:
    """The recruiter submitted on the site and confirmed it in the extension."""
    db = tenant.db
    submission = _own_ready(tenant, submission_id)
    if submissions.mark_applied(
        db, submission, actor=tenant.actor, user_id=tenant.user_id, via=AppliedVia.EXTENSION
    ):
        db.commit()
    return submissions.get(db, submission_id)
