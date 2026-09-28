import uuid
from dataclasses import fields
from decimal import Decimal

from app.modules.jobs.models import RemoteType
from app.modules.matching.filters import JobCriteria
from app.modules.matching.scoring import (
    CandidateFacts,
    Role,
    score,
    title_overlap,
    worth_ranking,
)


def criteria(**overrides) -> JobCriteria:
    values = {
        "job_id": uuid.uuid4(),
        "title": "Senior Java Developer",
        "must_have": ("Java", "Spring Boot", "PostgreSQL", "JUnit"),
        "nice_to_have": ("Kafka",),
        "min_years": Decimal(7),
        "city": "Dallas",
        "state": "TX",
        "country": "US",
        "remote_type": RemoteType.HYBRID,
        "employment_type": None,
        "pay_ceiling": None,
        "bill_rate": None,
        "rate_unit": None,
        "work_auth_allowed": (),
        "description": "",
    }
    return JobCriteria(**(values | overrides))


def facts(**overrides) -> CandidateFacts:
    values = {
        "id": uuid.uuid4(),
        "title": "Java Engineer",
        "years": Decimal(8),
        "skills": ["Java", "Spring Boot", "PostgreSQL", "JUnit", "Kafka"],
        "summary": None,
        "city": "Dallas",
        "state": "TX",
    }
    return CandidateFacts(**(values | overrides))


def test_facts_hold_no_protected_attributes():
    names = {f.name for f in fields(CandidateFacts)}
    for attribute in ("full_name", "name", "email", "phone", "age", "gender", "photo", "birth"):
        assert not any(attribute in name for name in names), attribute


def test_a_complete_candidate_scores_near_the_top():
    result = score(criteria(), facts())
    assert result.score >= 95
    assert result.summary == "Has all 4 must-haves · 8 yrs, 7+ asked"
    # The lists add what the summary doesn't say (chips and flags are shown on their own).
    assert result.strengths == ["Also has Kafka", "Current title: Java Engineer", "Based in Dallas"]
    assert result.gaps == []


def test_missing_skills_and_experience_lower_the_score_and_are_named():
    strong = score(criteria(), facts())
    weak = score(criteria(), facts(skills=["Java", "PostgreSQL"], years=Decimal(3)))
    assert weak.score < strong.score - 30
    assert weak.summary == "2 of 4 must-haves (missing Spring Boot and JUnit) · 3 yrs, 7+ asked"
    assert weak.gaps == ["4 yrs short of the minimum"]


def test_resume_text_counts_as_evidence():
    result = score(
        criteria(),
        facts(skills=["Java"], resume_text="Spring Boot services on Postgres, JUnit tests"),
    )
    assert all(item.found for item in result.coverage if item.kind == "must")
    assert {item.evidence for item in result.coverage if item.kind == "must"} == {
        "skills",
        "resume",
    }


def test_unknown_experience_is_scored_below_known():
    known = score(criteria(), facts(years=Decimal(7)))
    unknown = score(criteria(), facts(years=None))
    assert unknown.score < known.score
    assert unknown.summary == "Has all 4 must-haves · experience not on file"


def test_title_overlap_ignores_seniority_and_reads_synonyms():
    assert title_overlap("Senior Java Developer", "Java Engineer") == 1.0
    assert title_overlap("ICU Registered Nurse", "Charge Nurse") == 0.5
    assert title_overlap("Forklift Operator", "Registered Nurse") == 0.0


def test_past_roles_count_at_a_discount():
    past = facts(title="Engineering Manager", roles=[Role("Java Developer", "Acme", 4.0, False)])
    current = facts(title="Java Developer")
    assert score(criteria(), past).score < score(criteria(), current).score


def test_location_counts_for_onsite_jobs_only():
    same_city = score(criteria(), facts())
    other_city = score(criteria(), facts(city="Austin"))
    unknown = score(criteria(), facts(city=None, state=None))
    # Location is worth 5 points: same city 5, same state 3.5, unknown 2.5.
    assert same_city.score > other_city.score >= unknown.score
    assert "Based in Dallas" in same_city.strengths
    remote = criteria(remote_type=RemoteType.REMOTE)
    assert score(remote, facts(city="Austin")).score == score(remote, facts()).score


def test_similarity_blends_into_relevance():
    job = criteria()
    candidate = facts(title="Platform Engineer")
    assert score(job, candidate, similarity=1.0).score > score(job, candidate, similarity=0.0).score


def test_generic_role_words_barely_match():
    assert title_overlap("Senior Java Developer", "Electrical Engineer") < 0.25
    assert title_overlap("Senior Java Developer", "Java Engineer") == 1.0


def test_candidates_without_a_must_have_or_a_real_title_match_are_not_ranked():
    job = criteria()
    assert not worth_ranking(score(job, facts(title="Electrical Engineer", skills=["AutoCAD"])))
    assert worth_ranking(score(job, facts(title="Electrical Engineer", skills=["Java"])))
    assert worth_ranking(score(job, facts(title="Java Developer", skills=[])))
