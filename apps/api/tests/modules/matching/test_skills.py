import pytest

from app.modules.matching.skills import CandidateSkills, canonical, keyword_terms, spellings


@pytest.mark.parametrize(
    ("job", "resume"),
    [
        ("AWS", "Amazon Web Services"),
        ("PostgreSQL", "Postgres"),
        ("Kubernetes", "K8s"),
        ("Spring Boot", "Spring"),
        ("3-way matching", "Three-Way Matching"),
        ("NetSuite", "Oracle NetSuite"),
        ("RF scanner", "RF Scanning"),
        ("RN license", "Registered Nurse"),
        ("BLS certification", "BLS"),
        ("ICU experience", "Critical Care"),
        ("Selenium WebDriver", "Selenium"),
        ("REST APIs", "RESTful services"),
        ("ICD-10-CM", "ICD-10"),
        ("E/M coding", "Evaluation and Management"),
        ("10-key", "Ten Key"),
        ("Golang", "Go"),
        ("Node.js", "NodeJS"),
    ],
)
def test_the_same_skill_written_differently_has_one_key(job, resume):
    assert canonical(job) == canonical(resume)


@pytest.mark.parametrize(
    ("a", "b"),
    [("Java", "JavaScript"), ("SQL", "PostgreSQL"), ("C#", "C++"), ("Excel", "Access")],
)
def test_different_skills_keep_different_keys(a, b):
    assert canonical(a) != canonical(b)


def test_evidence_comes_from_the_skill_list_first():
    skills = CandidateSkills(["Advanced Excel", "Sit-Down Forklift"], "Excel wizard")
    assert skills.evidence("Excel") == "skills"
    # A longer skill covers a shorter one it contains.
    assert skills.evidence("forklift") == "skills"


def test_evidence_from_resume_text_needs_whole_words():
    text = "Built REST APIs in Java 17; tested with JUnit 5. Javascript for the admin UI."
    skills = CandidateSkills(["Java"], text)
    assert skills.evidence("JUnit") == "resume"
    assert skills.evidence("REST APIs") == "resume"
    assert skills.evidence("Kafka") is None
    # "Javascript" in the text isn't evidence of "Java", and vice versa.
    assert CandidateSkills([], "Javascript only").evidence("Java") is None


def test_short_keys_only_count_from_the_skill_list():
    # "go" is an English word; it only counts when listed as a skill.
    assert CandidateSkills([], "Ready to go the extra mile").evidence("Golang") is None
    assert CandidateSkills(["Go"], None).evidence("Golang") == "skills"
    # A two-letter credential that's safe to search for.
    assert CandidateSkills([], "Staff RN, telemetry unit").evidence("RN license") == "resume"


def test_coverage_marks_each_skill():
    coverage = CandidateSkills(["Java", "Postgres"], None).coverage(
        ["Java", "PostgreSQL", "JUnit"], ["Kafka"]
    )
    assert [(c.skill, c.kind, c.found, c.evidence) for c in coverage] == [
        ("Java", "must", True, "skills"),
        ("PostgreSQL", "must", True, "skills"),
        ("JUnit", "must", False, None),
        ("Kafka", "nice", False, None),
    ]


def test_spellings_and_keyword_terms():
    # Spellings are normalized like keys (a plural "s" dropped); search allows the "s" back.
    assert "amazon web service" in spellings(canonical("AWS"))
    terms = keyword_terms(["AWS", "Go"])
    assert "aws" in terms and "amazon web service" in terms and "golang" in terms
    assert "go" not in terms  # too short to search as a phrase
