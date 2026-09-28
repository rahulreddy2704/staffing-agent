"""Demo job orders for scripts/seed.py: 10 per agency, from the fixture job descriptions in
apps/api/tests/fixtures/jobs, through the real paste intake. Instead of Claude, a stand-in
returns each job's ground truth, so seeding is free, offline and repeatable. Clients are
created for the named companies, and the jobs get a spread of statuses, owners and priorities.
Activating a job runs matching (C3), so the active jobs come with ranked candidates.
"""

import json
import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from app.ai.llm import LLMResult, LLMUsage
from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.modules.auth.models import User
from app.modules.clients import service as clients
from app.modules.clients.schemas import ClientCreateIn
from app.modules.jobs import parsing, service
from app.modules.jobs.models import JobOrder, JobPriority, JobStatus
from app.modules.jobs.parsing import JobLocation, JobRates, ParsedJobOrder
from app.modules.jobs.schemas import JobPasteIn, JobUpdateIn
from app.modules.matching import service as matching
from app.modules.matching.models import MatchRun

FIXTURES = next(
    path
    for path in (
        Path(__file__).resolve().parents[1] / "apps" / "api" / "tests" / "fixtures" / "jobs",
        Path("/app/tests/fixtures/jobs"),
    )
    if path.exists()
)
JOBS = 10
_AUTH_LINE = re.compile(
    r"^.*(authoriz|sponsor|citizen|green card|\bgc\b|\bead\b|h-?1b|\btn\b|usc).*$", re.I | re.M
)
# (final status, priority) for the 10 demo jobs, in fixture order.
PLAN = [
    (JobStatus.ACTIVE, JobPriority.URGENT),
    (JobStatus.ACTIVE, JobPriority.HIGH),
    (JobStatus.ACTIVE, JobPriority.NORMAL),
    (JobStatus.ACTIVE, JobPriority.HIGH),
    (JobStatus.ACTIVE, JobPriority.NORMAL),
    (JobStatus.ON_HOLD, JobPriority.LOW),
    (JobStatus.ACTIVE, JobPriority.NORMAL),
    (JobStatus.FILLED, JobPriority.NORMAL),
    (JobStatus.DRAFT, JobPriority.NORMAL),
    (JobStatus.DRAFT, JobPriority.HIGH),
]


def to_parsed(truth: dict[str, Any], text: str) -> ParsedJobOrder:
    statement = _AUTH_LINE.search(text) if truth["work_auth_allowed"] else None
    return ParsedJobOrder(
        title=truth["title"],
        client_name=truth["client_name"],
        must_have_skills=truth["must_have_skills"],
        nice_to_have_skills=truth["nice_to_have_skills"],
        min_years_experience=truth["min_years_experience"],
        location=JobLocation(
            city=truth["city"], state=truth["state"], country="US" if truth["city"] else None
        ),
        remote_type=truth["remote_type"],
        employment_type=truth["employment_type"],
        duration=None,
        start_date=None,
        openings=truth["openings"],
        rates=JobRates(
            bill_rate=truth["bill_rate"],
            pay_rate_min=truth["pay_rate_min"],
            pay_rate_max=truth["pay_rate_max"],
            rate_unit=truth["rate_unit"],
        ),
        work_authorization_allowed=truth["work_auth_allowed"] if statement else [],
        work_authorization_statement=statement.group(0).strip() if statement else None,
        c2c_allowed=truth["c2c_allowed"],
        interview_process=None,
    )


class GroundTruthParser:
    model = "seed-ground-truth"

    def __init__(self, truths: list[dict[str, Any]]) -> None:
        self._truths = truths

    def structured(self, schema: type, messages: str, **options: Any) -> LLMResult:
        truth = next(t for t in self._truths if t["title"].lower() in messages.lower())
        return LLMResult(to_parsed(truth, messages), self.model, LLMUsage(0, 0), 0, None)


def seed_jobs(agency_id: uuid.UUID, owner_id: uuid.UUID) -> int:
    """Add demo jobs unless the agency already has some. Returns how many exist after."""
    with tenant_session(agency_id) as db:
        existing = db.scalar(select(func.count()).select_from(JobOrder)) or 0
        if existing:
            return existing
        team = list(db.scalars(select(User).where(User.is_active).order_by(User.created_at)))
        tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)
        truths = [
            t for t in json.loads((FIXTURES / "ground_truth.json").read_text(encoding="utf-8"))
            if t["kind"] == "paste"
        ][:JOBS]  # fmt: skip
        parsing.get_llm = lambda: GroundTruthParser(truths)  # type: ignore[assignment]

        for name in sorted({t["client_name"] for t in truths if t["client_name"]}):
            if clients.find_by_name(db, name) is None:
                clients.create_client(tenant, ClientCreateIn(name=name))

        for index, (truth, (status, priority)) in enumerate(zip(truths, PLAN, strict=True)):
            job = service.create_from_paste(
                tenant,
                JobPasteIn(
                    text=(FIXTURES / truth["file"]).read_text(encoding="utf-8"), priority=priority
                ),
            )
            owner = team[index % len(team)]
            service.update_job(tenant, job.id, JobUpdateIn(owner_user_id=owner.id))
            if status is JobStatus.DRAFT:
                continue
            service.activate_job(tenant, job.id)
            if status is not JobStatus.ACTIVE:
                service.update_job(tenant, job.id, JobUpdateIn(status=status))
        return db.scalar(select(func.count()).select_from(JobOrder)) or 0


def seed_matching(agency_id: uuid.UUID, owner_id: uuid.UUID) -> int:
    """Match open jobs that have never been matched (jobs seeded before matching existed).
    Returns how many runs were started."""
    started = 0
    with tenant_session(agency_id) as db:
        tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)
        matched = select(MatchRun.job_id)
        open_jobs = db.scalars(
            select(JobOrder.id).where(
                JobOrder.status.in_(matching.MATCHABLE), JobOrder.id.not_in(matched)
            )
        )
        for job_id in list(open_jobs):
            matching.request_run(tenant, job_id)
            started += 1
    return started
