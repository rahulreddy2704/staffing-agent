"""The weekly bench email (BS6): every Monday, each agency's owners get the last 7 days'
numbers (UTC days, today included).

Agencies come from lookup_bench_sales_agencies() (every agency that hasn't switched Bench Sales
off); each one is then read in its own tenant session. An agency with nobody on the bench and
nothing sent that week gets no email. One agency failing doesn't stop the others.
"""

import logging
import uuid

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import Role
from app.core.tenancy import cross_tenant_lookup, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.auth.models import Agency, User
from app.modules.bench import dashboard
from app.modules.integrations.email_sender import EmailMessage, get_email_sender

logger = logging.getLogger(__name__)
QUIET_SHOWN = 10


def _percent(value: float | None) -> str:
    return f"{round(value * 100)}%" if value is not None else "n/a"


def compose(agency: Agency, board: dashboard.Dashboard) -> tuple[str, str]:
    """The subject and plain-text body for one agency's week."""
    first, last = board.since.date(), board.generated_at.date()
    span = f"{first:%b %d} to {last:%b %d}"
    lines = [
        f"{agency.name}: Bench Sales, {span}",
        "",
        f"On the bench: {board.on_bench} consultants"
        + (
            f" (average {board.average_days:g} days, longest {board.longest_days})"
            if board.average_days is not None
            else ""
        ),
        f"Submissions: {board.submissions} ({board.submissions_per_day:g} a day); "
        f"{board.interviews} reached interview, {board.placements} placed",
        f"Interview rate {_percent(board.interview_rate)}, "
        f"placement rate {_percent(board.placement_rate)}",
        f"Requirements found: {board.requirements} ({_percent(board.c2c_share)} C2C)",
        f"Waiting on a vendor reply for over 48 hours: {board.follow_ups_due}",
    ]
    if board.by_recruiter:
        lines += ["", "Submissions by recruiter:"]
        lines += [f"- {row.name}: {row.submissions}" for row in board.by_recruiter]
    if board.quiet:
        lines += ["", f"No submissions in the last {dashboard.QUIET_DAYS} days:"]
        lines += [
            f"- {row.name} ({row.days_on_bench} days on the bench)"
            for row in board.quiet[:QUIET_SHOWN]
        ]
        if len(board.quiet) > QUIET_SHOWN:
            lines.append(f"- and {len(board.quiet) - QUIET_SHOWN} more")
    lines += ["", f"Open the dashboard: {get_settings().web_app_url}/bench/dashboard"]
    return f"Your bench, last 7 days: {board.submissions} submissions", "\n".join(lines)


def send_for(agency_id: uuid.UUID) -> int:
    """Email this agency's owners; returns how many got it."""
    with tenant_session(agency_id) as db:
        board = dashboard.build(db, days=dashboard.Period.WEEK)
        if board.on_bench == 0 and board.submissions == 0:
            return 0
        agency = db.get(Agency, agency_id)
        assert agency is not None  # the tenant session is bound to this agency
        owners = list(
            db.scalars(select(User).where(User.role == Role.OWNER, User.is_active.is_(True)))
        )
        subject, text = compose(agency, board)
        sender = get_email_sender()
        for owner in owners:
            sender.send(EmailMessage(to=owner.email, subject=subject, text=text))
        log_activity(
            db,
            actor=Actor.system(),
            action="bench.weekly_digest_sent",
            entity_type="agency",
            entity_id=agency_id,
            metadata={
                "recipients": len(owners),
                "week_start": str(board.since.date()),
                "week_end": str(board.generated_at.date()),
            },
        )
        db.commit()
        return len(owners)


def send_all() -> int:
    """Celery beat, Mondays: every bench-sales agency. Returns the agencies emailed."""
    found = cross_tenant_lookup("lookup_bench_sales_agencies")
    emailed = 0
    for agency_id in found.agency_ids if found else []:
        try:
            if send_for(agency_id):
                emailed += 1
        except Exception:
            logger.exception("the weekly bench email for agency %s failed", agency_id)
    return emailed
