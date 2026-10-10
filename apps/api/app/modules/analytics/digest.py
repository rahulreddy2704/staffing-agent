"""The weekly recruiting email (C7): every Monday, each owner gets last week's numbers (Monday to
Sunday, UTC), the same clock as the bench email.

Agencies come from lookup_recruitment_agencies() (Recruitment on); each one is then read in its
own tenant session. An agency with no recruiting activity that week gets nothing, and a person
with none is left out of the lists.

Each owner gets a week once: a send is recorded as an `analytics.weekly_digest_sent` activity on
that user, checked under an advisory lock per agency and week so two workers can't interleave.
A temporary mail failure (EmailDeliveryError) doesn't stop the other owners or agencies; the
sends that worked are recorded, then the error is raised so the Celery task retries, and the
retry mails only the owners who still lack it. A permanent refusal (a bad address) is logged and
not retried. Known gap: a crash after a message left and before its record is committed mails
that owner again on the retry.
"""

import logging
import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import Role
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.events.models import Activity
from app.modules.analytics import filters, schemas, service
from app.modules.auth.models import Agency, User
from app.modules.integrations.email_sender import (
    EmailDeliveryError,
    EmailMessage,
    get_email_sender,
)

logger = logging.getLogger(__name__)
ACTION = "analytics.weekly_digest_sent"
JOBS_SHOWN = 10


def last_full_week(today: date) -> date:
    """The Monday of the most recent complete Monday-to-Sunday week."""
    return filters.monday_of(today) - timedelta(days=7)


def _percent(value: float | None) -> str:
    return f"{round(value * 100)}%" if value is not None else "n/a"


def _duration(seconds: float | None) -> str:
    if seconds is None:
        return "n/a"
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if hours >= 48:
        return f"{hours // 24}d {hours % 24}h"
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def has_activity(board: schemas.AgencyDashboardOut) -> bool:
    return (
        any(stage.count for stage in board.funnel)
        or bool(board.time_to_submit.count)
        or any(row.total for row in board.work_done)
    )


def compose(agency: Agency, board: schemas.AgencyDashboardOut) -> tuple[str, str]:
    """The subject and plain-text body for one agency's week."""
    first, last = board.range.start, board.range.end
    tts = board.time_to_submit
    submitted = next(stage.count for stage in board.funnel if stage.key == "submitted")
    lines = [
        f"{agency.name}: recruiting, {first:%b %d} to {last:%b %d}",
        "",
        "Funnel (candidate and job pairs):",
    ]
    lines += [f"- {stage.label}: {stage.count}" for stage in board.funnel]
    lines += [
        "",
        f"Time to submit: median {_duration(tts.median_seconds)} over {tts.count} submittals "
        f"sent ({tts.within_30_minutes} within 30 minutes)",
        "Response rate: "
        + ", ".join(
            f"{row.label} {_percent(row.rate)} ({row.replied} of {row.contacted})"
            for row in board.response_by_channel
        ),
    ]
    sent = [row for row in board.submittals_by_recruiter.rows if row.total]
    if sent:
        lines += ["", "Submittals by recruiter:"]
        lines += [f"- {row.name}: {row.total}" for row in sent]
    worked = [row for row in board.work_done if row.total]
    if worked:
        lines += [
            "",
            "Work done (messages queued, matches reviewed, submittals made and approved):",
        ]
        lines += [
            f"- {row.name}: {row.messages}, {row.matches_reviewed}, "
            f"{row.submittals_made}, {row.submittals_approved}"
            for row in worked
        ]
    stuck = board.jobs_without_submittal
    if stuck.total:
        lines += ["", f"Jobs with no submittal 24 hours after they arrived: {stuck.total}"]
        for job in stuck.items[:JOBS_SHOWN]:
            where = f" ({job.client})" if job.client else ""
            who = f", {job.owner}" if job.owner else ""
            lines.append(
                f"- {job.title or 'Untitled job'}{where}: {job.hours_open // 24} days open{who}"
            )
        if stuck.total > JOBS_SHOWN:
            lines.append(f"- and {stuck.total - JOBS_SHOWN} more")
    lines += ["", f"Open the dashboard: {get_settings().web_app_url}/analytics"]
    return f"Your recruiting week: {submitted} submittals sent", "\n".join(lines)


def _already_sent(db: Session, owner_id: uuid.UUID, week_start: date) -> bool:
    return (
        db.scalar(
            select(Activity.id).where(
                Activity.action == ACTION,
                Activity.entity_id == owner_id,
                Activity.meta["week_start"].astext == str(week_start),
            )
        )
        is not None
    )


def send_for(agency_id: uuid.UUID, *, now: datetime | None = None) -> int:
    """Email this agency's owners last week's numbers; returns how many got it now. Raises the
    first EmailDeliveryError after recording the sends that worked."""
    now = now or datetime.now(UTC)
    week_start = last_full_week(now.date())
    with tenant_session(agency_id) as db:
        agency = db.get(Agency, agency_id)
        if agency is None or not agency.recruitment_enabled:
            return 0
        # Held until this transaction ends, so a second worker waits and then sees the records.
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": f"{ACTION}:{agency_id}:{week_start}"},
        )
        owners = db.scalars(
            select(User).where(User.role == Role.OWNER, User.is_active.is_(True)).order_by(User.id)
        )
        waiting = [owner for owner in owners if not _already_sent(db, owner.id, week_start)]
        if not waiting:
            return 0
        board = service.agency_dashboard(db, filters.week_range(week_start), now=now)
        if not has_activity(board):
            return 0
        subject, body = compose(agency, board)
        sender = get_email_sender()
        sent: list[User] = []
        retry: EmailDeliveryError | None = None
        for owner in waiting:
            try:
                sender.send(EmailMessage(to=owner.email, subject=subject, text=body))
            except EmailDeliveryError as error:
                logger.warning("the weekly email to owner %s will be retried: %s", owner.id, error)
                retry = retry or error
            except Exception:
                logger.exception("the weekly email to owner %s was refused", owner.id)
            else:
                sent.append(owner)
        for owner in sent:
            log_activity(
                db,
                actor=Actor.system(),
                action=ACTION,
                entity_type="user",
                entity_id=owner.id,
                metadata={"week_start": str(week_start), "week_end": str(board.range.end)},
            )
        db.commit()
        if retry is not None:
            raise retry
        return len(sent)


def send_all(*, now: datetime | None = None) -> int:
    """Celery beat, Mondays: every agency with Recruitment on. Returns the agencies emailed.
    Raises the first EmailDeliveryError once every agency was tried, so the task retries."""
    found = cross_tenant_lookup("lookup_recruitment_agencies")
    emailed = 0
    retry: EmailDeliveryError | None = None
    for agency_id in found.agency_ids if found else []:
        try:
            if send_for(agency_id, now=now):
                emailed += 1
        except EmailDeliveryError as error:
            retry = retry or error
        except Exception:
            logger.exception("the weekly recruiting email for agency %s failed", agency_id)
    if retry is not None:
        raise retry
    return emailed
