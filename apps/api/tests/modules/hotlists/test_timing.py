"""Done when: hotlists for 50 consultants generate in under 2 minutes.

50 marketable consultants against 1,000 open requirements (about two weeks of C2C postings
for a busy bench desk), with the AI answering each batch after a delay, so the run measures the
rules ranking over every pair plus the parallel AI calls.
"""

import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import normalize
from app.modules.candidates.models import (
    BenchStatus,
    Candidate,
    CandidateResume,
    CandidateSource,
    CandidateStatus,
    RateUnit,
    ResumeStatus,
    WorkAuthorization,
)
from app.modules.hotlists import rerank
from app.modules.hotlists import service as hotlists
from app.modules.hotlists.models import HotlistItem, HotlistRun, HotlistTrigger
from app.modules.hotlists.ranking import HOTLIST_SIZE, RERANK_LIMIT
from app.modules.hotlists.rerank import HotlistRerankOutput
from app.modules.jobs.models import (
    ApplyMethod,
    JobKind,
    JobOrder,
    JobSource,
    JobStatus,
    RemoteType,
)
from app.modules.matching.models import RunStatus
from app.modules.matching.rerank import CandidateAssessment
from tests.fakes import FakeLLM
from tests.support import signup

CONSULTANTS = 50
REQUIREMENTS = 1_000
BUDGET_SECONDS = 120
AI_DELAY_SECONDS = 0.2

FAMILIES = [
    ("Java Developer", ["Java", "Spring Boot", "Microservices"], ["Kafka", "AWS"]),
    ("Data Engineer", ["Python", "Spark", "SQL"], ["Airflow", "Snowflake"]),
    ("Senior .NET Developer", ["C#", ".NET Core", "SQL Server"], ["Azure"]),
    ("DevOps Engineer", ["AWS", "Terraform", "Kubernetes"], ["Jenkins", "Docker"]),
    ("QA Automation Engineer", ["Selenium", "Java", "TestNG"], ["Cucumber"]),
    ("React Developer", ["React", "TypeScript", "JavaScript"], ["Node.js"]),
    ("Salesforce Developer", ["Salesforce", "Apex", "Lightning"], ["LWC"]),
    ("Business Analyst", ["Requirements Gathering", "SQL", "JIRA"], ["Agile"]),
    ("SAP FICO Consultant", ["SAP FICO", "S/4HANA"], ["SAP MM"]),
    ("Data Scientist", ["Python", "Machine Learning", "SQL"], ["TensorFlow"]),
]
STATES = ["TX", "NC", "GA", "IL", "NJ", "CA"]
VISAS = [WorkAuthorization.H1B, WorkAuthorization.GC_EAD, WorkAuthorization.OPT_EAD, None]
_REQUIREMENT = re.compile(r'<requirement key="(r\d+)">', re.S)


def _posting(title: str, must: list[str], nice: list[str], n: int) -> str:
    duties = " ".join(
        f"Design, build and support {skill} components for the client's platform team; "
        f"work with product owners on {skill} delivery and production support."
        for skill in must + nice
    )
    return f"{title} ({n})\nC2C contract, 12 months.\nMust have: {', '.join(must)}.\n{duties}"


def _resume(title: str, must: list[str], nice: list[str]) -> str:
    roles = "\n".join(
        f"{title} at Company {i}, 20{14 + i}-20{16 + i}\n"
        + "\n".join(
            f"- Delivered {skill} work for a large enterprise program, owning design, code "
            f"review, testing and releases with {other}."
            for skill, other in zip(must + nice, reversed(must + nice), strict=True)
        )
        for i in range(4)
    )
    return f"{title}\nSkills: {', '.join(must + nice)}\n\nExperience\n{roles}"


def _seed(agency_id: uuid.UUID) -> None:
    now = datetime.now(UTC)
    with tenant_session(agency_id) as db:
        for n in range(REQUIREMENTS):
            title, must, nice = FAMILIES[n % len(FAMILIES)]
            state = STATES[n // len(FAMILIES) % len(STATES)]
            db.add(
                JobOrder(
                    kind=JobKind.EXTERNAL_REQUIREMENT,
                    status=JobStatus.ACTIVE,
                    source=JobSource.INBOX,
                    title=title,
                    description_raw=_posting(title, must, nice, n),
                    must_have_skills=must,
                    nice_to_have_skills=nice,
                    min_years_experience=Decimal(5),
                    state=state,
                    remote_type=[RemoteType.REMOTE, RemoteType.HYBRID, RemoteType.ONSITE][n % 3],
                    pay_rate_max=Decimal(55 + n % 40),
                    rate_unit=RateUnit.HOUR,
                    work_auth_blocked=["h1b"] if n % 7 == 0 else [],
                    tax_terms=["w2"] if n % 9 == 0 else ["c2c"],
                    end_client=f"Client {n % 120}",
                    apply_method=ApplyMethod.EMAIL,
                    vendor_contact_email=f"recruiter{n}@vendor.example",
                    posted_at=now - timedelta(hours=n % 300),
                    expires_at=now + timedelta(days=14),
                )
            )
        for n in range(CONSULTANTS):
            title, must, nice = FAMILIES[n % len(FAMILIES)]
            candidate = Candidate(
                id=uuid.uuid4(),
                full_name=f"Consultant {n}",
                name_key=normalize.name_key(f"Consultant {n}"),
                emails=[f"consultant.{n}@example.com"],
                title=title,
                city="Dallas",
                state=STATES[n % len(STATES)],
                country="US",
                work_authorization=VISAS[n % len(VISAS)],
                skills=must + nice,
                years_experience=Decimal(8),
                source=CandidateSource.RESUME_UPLOAD,
                status=CandidateStatus.ACTIVE,
                is_bench=True,
                bench_status=BenchStatus.MARKETING,
                bench_since=now.date() - timedelta(days=n),
                tax_terms_ok=["c2c"],
                target_rate_min=Decimal(50 + n % 30),
                target_rate_unit=RateUnit.HOUR,
                relocation_ok=n % 2 == 0,
            )
            db.add(candidate)
            text = _resume(title, must, nice)
            db.add(
                CandidateResume(
                    id=uuid.uuid4(),
                    candidate=candidate,
                    version=1,
                    filename="resume.txt",
                    content_type="text/plain",
                    file_size=len(text),
                    file_key=f"test/{uuid.uuid4().hex}",
                    file_sha256=uuid.uuid4().hex * 2,
                    status=ResumeStatus.PARSED,
                    raw_text=text,
                    parsed_json={"work_history": [], "education": [], "certifications": []},
                )
            )
        log_activity(
            db,
            actor=Actor.system(),
            action="test.seeded",
            entity_type="agency",
            entity_id=agency_id,
            metadata={"consultants": CONSULTANTS, "requirements": REQUIREMENTS},
        )
        db.commit()


def test_hotlists_for_50_consultants_generate_in_under_2_minutes(client, llm: FakeLLM):
    owner = signup(client)
    agency_id = uuid.UUID(owner.agency_id)
    _seed(agency_id)

    def slow_ai(text: str) -> HotlistRerankOutput:
        time.sleep(AI_DELAY_SECONDS)
        return HotlistRerankOutput(
            assessments=[
                CandidateAssessment(key=key, score=70, summary="Fits", strengths=[], gaps=[])
                for key in _REQUIREMENT.findall(text)
            ]
        )

    llm.handler = slow_ai
    started = time.perf_counter()
    with tenant_session(agency_id) as db:
        batch = hotlists.queue_batch(
            db, agency_id=agency_id, trigger=HotlistTrigger.MANUAL, actor=Actor.system()
        )
        assert batch is not None and len(batch.runs) == CONSULTANTS
        db.commit()  # Celery runs inline in tests: the whole batch ranks here
    elapsed = time.perf_counter() - started

    assert elapsed < BUDGET_SECONDS, f"{elapsed:.1f} s"
    with tenant_session(agency_id) as db:
        runs = list(db.query(HotlistRun).filter(HotlistRun.batch_id == batch.id))
        items = db.query(HotlistItem).count()
    assert {run.status for run in runs} == {RunStatus.COMPLETED}
    assert {run.ranker.value for run in runs} == {"ai"}
    assert items == CONSULTANTS * HOTLIST_SIZE
    # The AI calls ran in parallel: one after another they would take at least this long.
    batches = CONSULTANTS * (RERANK_LIMIT // rerank.BATCH_SIZE)
    assert runs[0].timings["ai"] < batches * AI_DELAY_SECONDS * 1000 / 4
    print(f"\n50 hotlists in {elapsed:.1f} s; stages (ms): {runs[0].timings}")
