"""The two analytics views (C7): the agency dashboard for owners and admins, and a recruiter's own
view. No HTTP here. The numbers are in metrics.py and queue.py."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.modules.analytics import metrics, queue, schemas
from app.modules.analytics.filters import Filters
from app.modules.auth.models import User
from app.modules.clients.models import Client
from app.modules.jobs.models import JobKind, JobOrder

JOB_OPTIONS = 200
CLIENT_OPTIONS = 500


def _now() -> datetime:
    return datetime.now(UTC)


def _range(f: Filters) -> schemas.RangeOut:
    return schemas.RangeOut(
        start=f.first_day,
        end=f.last_day,
        recruiter_id=f.recruiter_id,
        client_id=f.client_id,
        job_id=f.job_id,
    )


def options(db: Session, f: Filters, *, recruiters: bool) -> schemas.OptionsOut:
    """What the filter bar can pick: the recruiters (the agency view only), the clients and the
    most recent jobs of the chosen recruiter and client, and the chosen job itself."""
    people: list[schemas.PersonOut] = []
    if recruiters:
        wanted = User.is_active.is_(True) & User.role.in_(metrics.RECRUITING_ROLES)
        if f.recruiter_id is not None:
            wanted = wanted | (User.id == f.recruiter_id)
        people = [
            schemas.PersonOut(id=user_id, name=name)
            for user_id, name in db.execute(
                select(User.id, User.name).where(wanted).order_by(User.name)
            )
        ]
    owned = Filters(f.start, f.end, f.recruiter_id).job_conditions()
    clients = [
        schemas.PersonOut(id=client_id, name=name)
        for client_id, name in db.execute(
            select(Client.id, Client.name)
            .where(Client.id.in_(select(JobOrder.client_id).where(*owned)))
            .order_by(Client.name)
            .limit(CLIENT_OPTIONS)
        )
    ]
    narrowed = Filters(f.start, f.end, f.recruiter_id, f.client_id).job_conditions()
    pick = select(JobOrder.id, JobOrder.title, Client.name).outerjoin(
        Client, Client.id == JobOrder.client_id
    )
    jobs = [
        schemas.JobOptionOut(id=job_id, title=title, client=client)
        for job_id, title, client in db.execute(
            pick.where(*narrowed).order_by(JobOrder.received_at.desc()).limit(JOB_OPTIONS)
        )
    ]
    if f.job_id is not None and all(job.id != f.job_id for job in jobs):
        chosen = db.execute(
            pick.where(JobOrder.id == f.job_id, JobOrder.kind == JobKind.CLIENT_JOB_ORDER)
        ).first()
        if chosen is not None:
            jobs.append(schemas.JobOptionOut(id=chosen[0], title=chosen[1], client=chosen[2]))
    return schemas.OptionsOut(recruiters=people, clients=clients, jobs=jobs)


def agency_dashboard(
    db: Session, f: Filters, *, now: datetime | None = None, full: bool = False
) -> schemas.AgencyDashboardOut:
    """`full` lifts the length limits on the lists, for the CSV (the page shows the first rows)."""
    now = now or _now()
    return schemas.AgencyDashboardOut(
        generated_at=now,
        range=_range(f),
        funnel=metrics.funnel(db, f),
        time_to_submit=metrics.time_to_submit(db, f),
        submittals_by_recruiter=metrics.submittals_by_recruiter(db, f),
        response_by_channel=metrics.response_by_channel(db, f),
        response_by_template=metrics.response_by_template(db, f),
        jobs_without_submittal=metrics.jobs_without_submittal(
            db, f, now=now, limit=None if full else metrics.ALERT_LIMIT
        ),
        work_done=metrics.work_done(db, f),
        options=options(db, f, recruiters=True),
    )


def recruiter_view(
    db: Session, f: Filters, *, now: datetime | None = None, full: bool = False
) -> schemas.MyViewOut:
    """A recruiter's own numbers: `f.recruiter_id` is required. `full` as for agency_dashboard."""
    assert f.recruiter_id is not None
    now = now or _now()
    user = db.get(User, f.recruiter_id)
    if user is None:
        raise NotFoundError("That recruiter isn't in your agency.")
    return schemas.MyViewOut(
        generated_at=now,
        recruiter=schemas.PersonOut(id=user.id, name=user.name),
        range=_range(f),
        jobs=queue.my_jobs(db, f, now=now, limit=None if full else queue.MAX_JOBS),
        queue=queue.queue(db, f, None if full else queue.LIST_LIMIT),
        funnel=metrics.funnel(db, f),
        time_to_submit=metrics.time_to_submit(db, f),
        response_by_channel=metrics.response_by_channel(db, f),
        work_done=metrics.work_done(db, f),
        options=options(db, f, recruiters=False),
    )
