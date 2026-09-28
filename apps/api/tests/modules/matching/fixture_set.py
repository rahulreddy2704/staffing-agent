"""The matching evaluation set (tests/fixtures/matching): load it into an agency, run matching
on its 10 jobs, and score the results against the reviewer's top-5 picks.

Used by test_fixture_matching.py (rules ranking, fake vectors) and scripts/eval_matching.py
(real embeddings and AI ranking when the keys are set).

The Done-when measure: of the 50 picks (5 per job), the share the system ranks in its top 10
for that job. Target: at least 70%.
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.ai.embeddings import EmbeddingsUnavailableError
from app.core.security import Role
from app.core.tenancy import TenantContext, tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.candidates import embedding, normalize
from app.modules.candidates.models import (
    Candidate,
    CandidateResume,
    CandidateSource,
    CandidateStatus,
    RateUnit,
    ResumeStatus,
    WorkAuthorization,
)
from app.modules.jobs import service as jobs
from app.modules.jobs.schemas import JobCreateIn
from app.modules.matching.models import Match, MatchRun

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "matching"
TOP_N = 10
TARGET = 0.70
# Embedding in small chunks, waiting out rate limits (new Voyage accounts get a few requests a
# minute). Already-embedded candidates are skipped on a retry.
EMBED_CHUNK = 25
EMBED_ATTEMPTS = 8
EMBED_WAIT_SECONDS = 20


def _read(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_candidates(agency_id: uuid.UUID, *, embed: bool) -> dict[uuid.UUID, str]:
    """Add every fixture candidate; returns candidate id -> fixture key."""
    keys: dict[uuid.UUID, str] = {}
    with tenant_session(agency_id) as db:
        for person in _read("candidates.json"):
            candidate = Candidate(
                id=uuid.uuid4(),
                full_name=person["full_name"],
                name_key=normalize.name_key(person["full_name"]),
                emails=[person["email"]],
                phones=[person["phone"]],
                title=person["title"],
                summary=person["summary"],
                city=person["city"],
                state=person["state"],
                country=person["country"],
                work_authorization=(
                    WorkAuthorization(person["work_authorization"])
                    if person["work_authorization"]
                    else None
                ),
                skills=person["skills"],
                years_experience=(
                    Decimal(str(person["years_experience"]))
                    if person["years_experience"] is not None
                    else None
                ),
                rate_expectation=(
                    Decimal(str(person["rate_expectation"]))
                    if person["rate_expectation"] is not None
                    else None
                ),
                rate_unit=RateUnit(person["rate_unit"]) if person["rate_unit"] else None,
                source=CandidateSource.RESUME_UPLOAD,
                status=CandidateStatus(person["status"]),
                email_opt_out=person["email_opt_out"],
                sms_opt_in=person["sms_opt_in"],
            )
            db.add(candidate)
            db.add(
                CandidateResume(
                    id=uuid.uuid4(),
                    candidate=candidate,
                    version=1,
                    filename=f"{person['key']}.txt",
                    content_type="text/plain",
                    file_size=len(person["resume_text"]),
                    file_key=f"eval/{person['key']}.txt",
                    file_sha256=uuid.uuid4().hex * 2,
                    status=ResumeStatus.PARSED,
                    raw_text=person["resume_text"],
                    parsed_json={
                        "work_history": person["work_history"],
                        "education": person["education"],
                        "certifications": person["certifications"],
                    },
                )
            )
            log_activity(
                db,
                actor=Actor.system(),
                action="candidate.created",
                entity_type="candidate",
                entity_id=candidate.id,
                metadata={"via": "matching_eval"},
            )
            keys[candidate.id] = person["key"]
        db.commit()
    if embed:
        ids = list(keys)
        for start in range(0, len(ids), EMBED_CHUNK):
            _embed_with_retries(agency_id, ids[start : start + EMBED_CHUNK])
    return keys


def _embed_with_retries(agency_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    for attempt in range(1, EMBED_ATTEMPTS + 1):
        try:
            embedding.embed_candidates(agency_id, ids)
            return
        except EmbeddingsUnavailableError:
            if attempt == EMBED_ATTEMPTS:
                raise
            time.sleep(EMBED_WAIT_SECONDS)


def create_jobs(agency_id: uuid.UUID, owner_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """Create and activate the 10 jobs (activation runs matching); returns key -> job id."""
    ids: dict[str, uuid.UUID] = {}
    for spec in _read("jobs.json"):
        body = {k: v for k, v in spec.items() if k not in ("key", "description")}
        body["description_raw"] = spec["description"]
        with tenant_session(agency_id) as db:
            tenant = TenantContext(db=db, agency_id=agency_id, user_id=owner_id, role=Role.OWNER)
            job = jobs.create_manual(tenant, JobCreateIn.model_validate(body))
            jobs.activate_job(tenant, job.id)
            ids[spec["key"]] = job.id
    return ids


@dataclass
class JobResult:
    key: str
    title: str
    remote: bool
    picks: list[str]
    top: list[str]
    ranks: dict[str, int | None]
    ranker: str | None
    seconds: float
    eligible: int
    warning: str | None = None

    @property
    def hits(self) -> int:
        return sum(1 for pick in self.picks if pick in self.top[:TOP_N])

    @property
    def top5_overlap(self) -> int:
        return len(set(self.picks) & set(self.top[:5]))


@dataclass
class Report:
    jobs: list[JobResult] = field(default_factory=list)

    @property
    def hits(self) -> int:
        return sum(job.hits for job in self.jobs)

    @property
    def picks(self) -> int:
        return sum(len(job.picks) for job in self.jobs)

    @property
    def recall(self) -> float:
        return self.hits / self.picks if self.picks else 0.0

    def as_json(self) -> dict[str, Any]:
        return {
            "recall_at_10": round(self.recall, 3),
            "hits": self.hits,
            "picks": self.picks,
            "target": TARGET,
            "jobs": [job.__dict__ | {"hits": job.hits} for job in self.jobs],
        }


def evaluate(
    agency_id: uuid.UUID, job_ids: dict[str, uuid.UUID], keys: dict[uuid.UUID, str]
) -> Report:
    picks = _read("picks.json")
    specs = {spec["key"]: spec for spec in _read("jobs.json")}
    report = Report()
    with tenant_session(agency_id) as db:
        for job_key, job_id in job_ids.items():
            ranked = db.scalars(
                select(Match)
                .where(Match.job_id == job_id, Match.rank.is_not(None))
                .order_by(Match.rank)
            )
            top = [keys[match.candidate_id] for match in ranked]
            run = db.scalar(
                select(MatchRun)
                .where(MatchRun.job_id == job_id)
                .order_by(MatchRun.created_at.desc())
                .limit(1)
            )
            job_picks = picks[job_key]["picks"]
            report.jobs.append(
                JobResult(
                    key=job_key,
                    title=specs[job_key]["title"],
                    remote=specs[job_key]["remote_type"] == "remote",
                    picks=job_picks,
                    top=top[:TOP_N],
                    ranks={p: (top.index(p) + 1 if p in top else None) for p in job_picks},
                    ranker=run.ranker.value if run and run.ranker else None,
                    seconds=(run.timings.get("total", 0) / 1000) if run else 0.0,
                    eligible=run.eligible_count if run else 0,
                    warning=run.warning if run else None,
                )
            )
    return report
