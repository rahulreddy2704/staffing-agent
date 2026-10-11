"""Matching runs: started on activation, ranked by rules or the AI, re-run safely."""

import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.ai.embeddings import EmbeddingsUnavailableError
from app.ai.llm import LLMUnavailableError
from app.core.tenancy import tenant_session
from app.events.activity import log_activity
from app.events.actor import Actor
from app.modules.matching.models import MatchRun, RunStatus, RunTrigger
from app.modules.matching.rerank import CandidateAssessment, RerankOutput
from tests.modules.matching.helpers import (
    active_job,
    add_candidate,
    ai_scores,
    create_job,
    matches,
    ranked_ids,
    rerun,
)
from tests.support import API, actions, signup

JAVA = ["Java", "Spring Boot", "PostgreSQL"]


@pytest.fixture
def owner(client):
    return signup(client)


def test_activating_a_job_runs_matching_ranked_by_rules_without_ai(client, owner, admin_engine):
    best = add_candidate(
        owner, "Ana Best", skills=[*JAVA, "Kafka"], years=9, title="Java Developer"
    )
    partial = add_candidate(owner, "Bo Partial", skills=["Java"], years=3)
    job = active_job(client, owner)

    listing = matches(client, owner, job["id"])
    run = listing["run"]
    assert run["status"] == "completed"
    assert run["trigger"] == "activation"
    assert run["ranker"] == "rules"
    assert "AI ranking isn't set up" in run["warning"]
    assert set(run["timings"]) == {"embed", "filter", "retrieve", "rank", "total"}
    assert ranked_ids(listing) == [best, partial]
    top, second = listing["items"]
    assert (top["rank"], second["rank"]) == (1, 2)
    assert top["scored_by"] == "rules" and top["score"] > second["score"]
    assert top["reasons"]["summary"] == "Has all 3 must-haves · 9 yrs, 5+ asked"
    assert [(c["skill"], c["found"]) for c in second["skill_coverage"]] == [
        ("Java", True), ("Spring Boot", False), ("PostgreSQL", False), ("Kafka", False),
    ]  # fmt: skip
    assert listing["counts"] == {
        "new": 2, "shortlisted": 0, "rejected": 0, "contacted": 0, "applied": 0,
    }  # fmt: skip
    assert {"match_run.requested", "match_run.completed"} <= set(
        actions(admin_engine, owner.agency_id)
    )

    timeline = client.get(f"{API}/jobs/{job['id']}/activity", headers=owner.headers).json()["items"]
    latest = [a["action"] for a in timeline][:3]
    assert latest[0] == "match_run.completed"
    # Written in one transaction, so they share a timestamp.
    assert set(latest[1:]) == {"match_run.requested", "job.activated"}


def test_the_ai_reranks_the_top_candidates(client, owner, llm):
    rules_first = add_candidate(owner, "Cara Rules", skills=[*JAVA, "Kafka"], years=10)
    ai_first = add_candidate(owner, "Dev AI", skills=JAVA, years=6, summary="Payments platform")
    ai_scores(llm, lambda profile: 96 if "Payments platform" in profile else 71)
    job = active_job(client, owner)

    listing = matches(client, owner, job["id"])
    assert listing["run"]["ranker"] == "ai"
    assert listing["run"]["prompt_id"] == "match_rerank@v1"
    assert listing["run"]["model"] == "fake-claude"
    assert listing["run"]["warning"] is None
    assert ranked_ids(listing) == [ai_first, rules_first]
    top = listing["items"][0]
    assert (top["score"], top["scored_by"]) == (96, "ai")
    assert top["rules_score"] < listing["items"][1]["rules_score"]
    assert top["reasons"]["summary"].startswith("Assessed c0")


def test_the_ai_never_sees_protected_or_identifying_details(client, owner, llm):
    add_candidate(
        owner,
        "Priya Raman",
        skills=JAVA,
        work_authorization="h4_ead",
        summary="Priya is a mother of two; she has led Java teams since she was 25 years old.",
        resume_text="Priya Raman\npriya.raman@example.com\n(214) 555-0100\nDallas, TX\nJava",
        work_history=[
            {
                "title": "Lead Java Engineer",
                "company": "Acme",
                "start_date": "2019-01",
                "end_date": None,
                "is_current": True,
            }
        ],  # fmt: skip
    )
    ai_scores(llm, lambda profile: 80)
    active_job(client, owner, work_auth_allowed=[])

    [call] = llm.calls
    sent = call["text"]
    assert '<candidate key="c01">' in sent
    assert "Lead Java Engineer at Acme" in sent
    for leaked in ("Priya", "Raman", "priya.raman", "555-0100", "Dallas", "TX", "h4_ead",
                   "mother", " she ", "25 years old", "2019"):  # fmt: skip
        assert leaked not in sent, leaked


def test_a_strength_claiming_a_missing_must_have_is_dropped(client, owner, llm):
    add_candidate(owner, "Eli Gap", skills=["Java", "Spring Boot"])

    def handler(text: str) -> RerankOutput:
        return RerankOutput(
            assessments=[
                CandidateAssessment(
                    key="c01",
                    score=88,
                    summary="Strong Java",
                    strengths=["8 yrs Java", "Deep PostgreSQL tuning"],
                    gaps=[],
                )
            ]
        )

    llm.handler = handler
    job = active_job(client, owner)
    [item] = matches(client, owner, job["id"])["items"]
    assert item["reasons"]["strengths"] == ["8 yrs Java"]


@pytest.mark.parametrize(
    "failure",
    [
        LLMUnavailableError("busy"),
        RerankOutput(assessments=[]),  # skipped every candidate
    ],
)
def test_ai_failures_fall_back_to_rules_with_a_warning(client, owner, llm, failure):
    add_candidate(owner, "Flo Fallback", skills=JAVA)
    llm.handler = lambda text: failure
    job = active_job(client, owner)
    listing = matches(client, owner, job["id"])
    assert listing["run"]["status"] == "completed"
    assert listing["run"]["ranker"] == "rules"
    assert "ranked by rules" in listing["run"]["warning"]
    assert listing["items"][0]["scored_by"] == "rules"


def test_many_candidates_are_ranked_in_parallel_batches(client, owner, llm):
    for index in range(35):
        add_candidate(owner, f"Person {index:02d}", skills=JAVA, years=index % 12 + 1)
    ai_scores(llm, lambda profile: 70)
    job = active_job(client, owner)
    listing = matches(client, owner, job["id"], limit=100)
    assert listing["run"]["ranked_count"] == 30
    assert listing["total"] == 30
    assert len(llm.calls) == 6  # 30 candidates in batches of 5


def test_vector_search_is_used_and_the_job_vector_reused(client, owner, embedder):
    add_candidate(owner, "Gia Vector", skills=JAVA, embed=True)
    job = active_job(client, owner)
    listing = matches(client, owner, job["id"])
    assert listing["run"]["used_embeddings"] is True
    assert listing["items"][0]["similarity"] is not None
    job_calls = len(embedder.calls)

    rerun(client, owner, job["id"])
    assert len(embedder.calls) == job_calls  # unchanged job: the stored vector is reused


def test_a_vector_failure_leaves_keyword_search(client, owner, embedder):
    add_candidate(owner, "Hana Keyword", skills=JAVA)
    embedder.error = EmbeddingsUnavailableError("down")
    job = active_job(client, owner)
    listing = matches(client, owner, job["id"])
    assert listing["run"]["used_embeddings"] is False
    assert "only keyword search ran" in listing["run"]["warning"]
    assert len(listing["items"]) == 1


def test_a_rerun_keeps_decisions_and_drops_undecided_misses(client, owner):
    kept = add_candidate(owner, "Ivy Kept", skills=JAVA)
    dropped = add_candidate(owner, "Jay Dropped", skills=JAVA)
    shortlisted = add_candidate(owner, "Kai Shortlisted", skills=JAVA)
    job = active_job(client, owner)
    by_candidate = {i["candidate"]["id"]: i for i in matches(client, owner, job["id"])["items"]}
    response = client.patch(
        f"{API}/matches/{by_candidate[shortlisted]['id']}",
        json={"status": "shortlisted"},
        headers=owner.headers,
    )
    assert response.status_code == 200

    # Both drop out of the next run: one undecided, one shortlisted.
    for person in (dropped, shortlisted):
        response = client.patch(
            f"{API}/candidates/{person}", json={"status": "placed"}, headers=owner.headers
        )
        assert response.status_code == 200, response.text
    rerun(client, owner, job["id"])
    listing = matches(client, owner, job["id"])
    items = {i["candidate"]["id"]: i for i in listing["items"]}
    assert set(items) == {kept, shortlisted}
    assert items[kept]["rank"] == 1
    assert items[shortlisted]["rank"] is None
    assert items[shortlisted]["status"] == "shortlisted"


def test_run_requests_are_refused_while_one_is_queued_or_for_inactive_jobs(client, owner):
    draft = create_job(client, owner)
    response = client.post(f"{API}/jobs/{draft['id']}/matches/run", headers=owner.headers)
    assert response.status_code == 409
    assert response.json()["detail"] == "Activate the job to match candidates."

    job = active_job(client, owner)
    _queued_run(owner, job["id"])
    response = client.post(f"{API}/jobs/{job['id']}/matches/run", headers=owner.headers)
    assert response.status_code == 409
    assert response.json()["detail"] == "Matching is already running for this job."

    response = client.patch(
        f"{API}/jobs/{job['id']}", json={"status": "filled"}, headers=owner.headers
    )
    assert response.status_code == 200
    response = client.post(f"{API}/jobs/{job['id']}/matches/run", headers=owner.headers)
    assert response.status_code == 409


def test_a_stuck_run_is_replaced(client, owner):
    job = active_job(client, owner)
    stuck = _queued_run(owner, job["id"], age=timedelta(hours=1))
    run = rerun(client, owner, job["id"])
    assert run["id"] != str(stuck)
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        assert db.get(MatchRun, stuck).status is RunStatus.FAILED


def test_editing_the_requirements_marks_results_out_of_date(client, owner):
    job = active_job(client, owner)
    assert matches(client, owner, job["id"])["stale"] is False
    client.patch(
        f"{API}/jobs/{job['id']}", json={"must_have_skills": ["Java", "AWS"]}, headers=owner.headers
    )
    assert matches(client, owner, job["id"])["stale"] is True
    rerun(client, owner, job["id"])
    assert matches(client, owner, job["id"])["stale"] is False


def test_making_an_on_hold_job_active_again_rematches(client, owner):
    job = active_job(client, owner)
    for status in ("on_hold", "active"):
        response = client.patch(
            f"{API}/jobs/{job['id']}", json={"status": status}, headers=owner.headers
        )
        assert response.status_code == 200
    assert matches(client, owner, job["id"])["run"]["trigger"] == "reactivation"


def test_a_crash_marks_the_run_failed(client, owner, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("database fell over")

    monkeypatch.setattr("app.modules.matching.pipeline.filters.count_exclusions", boom)
    job = active_job(client, owner)
    run = matches(client, owner, job["id"])["run"]
    assert run["status"] == "failed"
    assert run["error"] == "Matching failed. Try running it again."


def test_a_run_over_hundreds_of_candidates_stays_within_budget(client, owner):
    roles = [(JAVA, "Java Developer"), (["BLS", "ACLS"], "Registered Nurse"), (["Excel"], "Clerk")]
    for index in range(300):
        skills, title = roles[index % 3]
        add_candidate(owner, f"Pool {index:03d}", skills=skills, title=title, years=index % 15)
    started = time.perf_counter()
    job = active_job(client, owner)
    elapsed = time.perf_counter() - started
    run = matches(client, owner, job["id"])["run"]
    assert run["eligible_count"] == 300
    assert run["ranked_count"] == 30
    # Without the AI's latency, the run is well inside the 10-second goal.
    assert run["timings"]["total"] < 3_000
    assert elapsed < 10


def _queued_run(owner, job_id: str, age: timedelta = timedelta(0)) -> uuid.UUID:
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        run = MatchRun(
            id=uuid.uuid4(),
            job_id=uuid.UUID(job_id),
            trigger=RunTrigger.MANUAL,
            status=RunStatus.QUEUED,
            created_at=datetime.now(UTC) - age,
        )
        db.add(run)
        log_activity(
            db,
            actor=Actor.system(),
            action="match_run.requested",
            entity_type="match_run",
            entity_id=run.id,
            metadata={},
        )
        db.commit()
        return run.id


def test_a_job_nobody_matches_completes_empty_without_ai_calls(client, owner, llm):
    add_candidate(owner, "Kit Nurse", title="Registered Nurse", skills=["BLS"])
    ai_scores(llm, lambda profile: 90)
    job = active_job(client, owner)
    listing = matches(client, owner, job["id"])
    assert listing["items"] == []
    assert listing["run"]["status"] == "completed"
    assert (listing["run"]["ranker"], listing["run"]["warning"]) == ("rules", None)
    assert llm.calls == []
