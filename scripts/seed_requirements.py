"""Demo requirements for scripts/seed.py: two vendor postings from the test fixtures, put through
the real intake (paste, then parse, then the bench match). The parse is a ground-truth stub, as
seed_jobs does for client jobs, because the demo has no AI key. Skipped when the agency already
has requirements, so the open requirement shows its bench matches.
"""

import uuid
from typing import Any

from sqlalchemy import func, or_, select

from app.ai.llm import LLMResult, LLMUsage
from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.modules.jobs import parsing
from app.modules.jobs.models import JobKind, JobOrder
from app.modules.requirements import service
from app.modules.requirements.schemas import RequirementPasteIn

import seed_jobs

REQUIREMENTS = seed_jobs.FIXTURES.parent / "requirements"
# The fixture file, a phrase only its posting contains (the stub's key), and what the parse reads.
DEMO = [
    {
        "file": "r01.txt",
        "marker": "Job Title: Java Developer",
        "title": "Java Developer",
        "must_have_skills": ["Java", "Spring Boot"],
        "nice_to_have_skills": ["Kafka", "AWS"],
        "min_years_experience": 8,
        "bill_rate": 65,
        "work_auth_allowed": [],
    },
    {
        "file": "r04.txt",
        "marker": "Title: Data Engineer (Spark / Databricks)",
        "title": "Data Engineer (Spark / Databricks)",
        "must_have_skills": ["Spark", "SQL"],
        "nice_to_have_skills": ["Python", "AWS"],
        "min_years_experience": 7,
        "bill_rate": None,
        "work_auth_allowed": ["us_citizen", "green_card", "gc_ead"],
    },
    # The same role from two vendors: the feed shows one card with "2 vendors".
    {
        "file": "dedupe/d01a.txt",
        "marker": "Job Title: Sr. Java Developer",
        "title": "Sr. Java Developer",
        "must_have_skills": ["Java", "Spring Boot"],
        "nice_to_have_skills": ["Kafka", "Docker"],
        "min_years_experience": 10,
        "bill_rate": 68,
        "work_auth_allowed": [],
    },
    {
        "file": "dedupe/d01b.txt",
        "marker": "from Aspenwise Technologies",
        "title": "Senior Java Developer",
        "must_have_skills": ["Java", "Spring Boot"],
        "nice_to_have_skills": ["Kafka", "Docker"],
        "min_years_experience": 10,
        "bill_rate": 70,
        "work_auth_allowed": [],
    },
]


def _truth(demo: dict[str, Any]) -> dict[str, Any]:
    """The keys seed_jobs.to_parsed reads."""
    return demo | {
        "client_name": None,
        "city": None,
        "state": None,
        "remote_type": "remote",
        "employment_type": None,
        "openings": 1,
        "pay_rate_min": None,
        "pay_rate_max": None,
        "rate_unit": "hour",
        "c2c_allowed": True,
    }


class _GroundTruthParser:
    model = "seed-ground-truth"

    def __init__(self, truths: list[dict[str, Any]]) -> None:
        self._truths = truths

    def structured(self, schema: type, messages: str, **options: Any) -> LLMResult:
        truth = next(t for t in self._truths if t["marker"] in messages)
        parsed = seed_jobs.to_parsed(truth, messages)
        return LLMResult(parsed, self.model, LLMUsage(0, 0), 0, None)


def seed_requirements(agency_id: uuid.UUID, owner_id: uuid.UUID) -> int:
    """Add each demo requirement the agency has no live copy of (by its posting text). An expired
    copy does not count: the feed hides it, so it is pasted again. Returns how many external
    requirements the agency has after."""
    with tenant_session(agency_id) as db:
        tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)
        parsing.get_llm = lambda: _GroundTruthParser([_truth(d) for d in DEMO])  # type: ignore[assignment]
        for demo in DEMO:
            text = (REQUIREMENTS / demo["file"]).read_text(encoding="utf-8").strip()
            posted = db.scalar(
                select(JobOrder.id).where(
                    JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT,
                    JobOrder.description_raw == text,
                    or_(JobOrder.expires_at.is_(None), JobOrder.expires_at > func.now()),
                )
            )
            if posted is None:
                service.paste_requirement(tenant, RequirementPasteIn(text=text))
        return db.scalar(
            select(func.count()).select_from(JobOrder).where(
                JobOrder.kind == JobKind.EXTERNAL_REQUIREMENT
            )
        ) or 0
