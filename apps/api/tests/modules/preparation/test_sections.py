"""Section extraction: the base resume as numbered pieces (no AI)."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.modules.candidates import extract
from app.modules.preparation.sections import heading, read_base_resume, split_sections
from tests.modules.preparation.helpers import RESUME, SKILLS, WORK_HISTORY

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "resumes"


def base_of(text: str, history: list[dict], *, summary: str | None = None, skills=SKILLS):
    candidate = SimpleNamespace(
        full_name="Ravi Kumar", title="Java Developer", city="Dallas", state="TX",
        summary=summary, skills=skills, years_experience=8,
    )  # fmt: skip
    resume = SimpleNamespace(
        id="res-1", raw_text=text,
        parsed_json={"work_history": history, "education": [], "certifications": []},
    )  # fmt: skip
    return read_base_resume(candidate, resume)


def test_headings_are_recognised_in_their_usual_spellings():
    assert heading("PROFESSIONAL EXPERIENCE") == ("experience", "")
    assert heading("Employment History:") == ("experience", "")
    assert heading("EDUCATION & TRAINING") == ("education", "")
    assert heading("Skills: Java, Python") == ("skills", "Java, Python")
    assert heading("Developed payment services for the experience team") is None


def test_a_bench_resume_splits_into_summary_roles_bullets_and_environment():
    base = base_of(RESUME, WORK_HISTORY)
    assert [p.id for p in base.summary] == ["s0", "s1"]
    assert base.summary[0].text.startswith("8 years of experience")
    first, second = base.roles
    assert (first.company, first.title) == ("First Harbor Bank", "Java Developer")
    assert [b.id for b in first.bullets] == ["r0b0", "r0b1", "r0b2"]
    assert (
        first.bullets[2].text == "Streamed account events to Kafka topics for downstream reporting."
    )
    assert first.environment is not None and first.environment.id == "r0env"
    assert "Kafka" in first.environment.text
    # "Responsibilities:" and the header lines (client, role, dates) aren't bullets.
    assert all("Responsibilities" not in b.text and "Client:" not in b.text for b in first.bullets)
    assert [b.text for b in second.bullets] == [
        "Maintained internal billing tools written in Java.",
        "Automated builds and deployments with Jenkins pipelines.",
    ]
    assert base.piece("r1b1").text.startswith("Automated builds")
    assert base.role_of("r1b1") is second
    assert base.piece("r9b0") is None


def test_wrapped_lines_join_the_bullet_they_continue():
    text = (
        "Experience\nAcme Corp 2020 - 2024\nAnalyst\n"
        "• Built dashboards in Tableau for the finance\nteam and the sales leadership.\n"
        "• Cleaned data in SQL.\n"
    )
    history = [{"title": "Analyst", "company": "Acme Corp", "is_current": False}]
    [role] = base_of(text, history).roles
    assert [b.text for b in role.bullets] == [
        "Built dashboards in Tableau for the finance team and the sales leadership.",
        "Cleaned data in SQL.",
    ]


def test_a_title_line_above_the_company_belongs_to_the_next_role():
    text = (
        "Experience\nData Engineer\nBeta LLC | 2022 - Present\n• Built Spark jobs.\n"
        "Data Analyst\nAlpha Inc | 2019 - 2022\n• Wrote SQL reports.\n"
    )
    history = [
        {"title": "Data Engineer", "company": "Beta LLC", "is_current": True},
        {"title": "Data Analyst", "company": "Alpha Inc", "is_current": False},
    ]
    first, second = base_of(text, history).roles
    assert [b.text for b in first.bullets] == ["Built Spark jobs."]
    assert [b.text for b in second.bullets] == ["Wrote SQL reports."]


def test_a_bullet_naming_the_next_company_is_not_its_header():
    text = (
        "Experience\nBeta LLC | 2022 - Present\n• Migrated reports off Oracle to Snowflake.\n"
        "Oracle | 2019 - 2022\n• Supported database customers.\n"
    )
    history = [
        {"title": "Engineer", "company": "Beta LLC", "is_current": True},
        {"title": "Support Engineer", "company": "Oracle", "is_current": False},
    ]
    first, second = base_of(text, history).roles
    assert [b.text for b in first.bullets] == ["Migrated reports off Oracle to Snowflake."]
    assert [b.text for b in second.bullets] == ["Supported database customers."]


def test_a_role_missing_from_the_text_has_no_bullets_and_keeps_its_parsed_fields():
    history = [*WORK_HISTORY, {"title": "Intern", "company": "Nowhere Labs", "is_current": False}]
    base = base_of(RESUME, history)
    assert base.roles[2].bullets == ()
    assert base.roles[2].company == "Nowhere Labs"


def test_without_a_summary_section_the_candidates_summary_is_split_into_points():
    text = "Experience\nAcme Corp 2020 - 2024\n• Built things in Java.\n"
    base = base_of(text, [{"company": "Acme Corp"}], summary="Java developer. Ships on time.")
    assert [p.text for p in base.summary] == ["Java developer.", "Ships on time."]


def test_projects_become_named_pieces_with_bullets():
    text = (
        "Projects\nPayments Gateway\n• Built the card tokenization service in Go.\n"
        "Fraud Scoring\n• Trained a gradient boosting model in Python.\n"
    )
    base = base_of(text, [])
    assert [(p.id, p.name) for p in base.projects] == [
        ("p0", "Payments Gateway"),
        ("p1", "Fraud Scoring"),
    ]
    assert base.piece("p1b0").text == "Trained a gradient boosting model in Python."
    assert base.project_of("p1b0").name == "Fraud Scoring"


def test_split_sections_puts_lines_before_the_first_heading_in_the_header():
    sections = split_sections("Ravi Kumar\nDallas, TX\nSkills\nJava\n")
    assert sections == {"header": ["Ravi Kumar", "Dallas, TX"], "skills": ["Java"]}


@pytest.mark.parametrize("count", [50])
def test_every_fixture_resume_role_gets_its_bullets(count):
    """Across the 50 C1 fixture resumes (PDF and DOCX, many layouts), every role is found and
    no header line (company or dates) is taken for a bullet."""
    truth = json.loads((FIXTURES / "ground_truth.json").read_text("utf-8"))
    assert len(truth) == count
    for entry in truth:
        data = (FIXTURES / entry["file"]).read_bytes()
        text = extract.extract_text(data, extract.detect_kind(data))
        history = [
            {"title": r["title"], "company": r["company"], "start_date": r["start"],
             "end_date": r["end"], "is_current": r["end"] is None}
            for r in entry["work_history"]
        ]  # fmt: skip
        base = base_of(text, history, skills=entry["skills"])
        for role in base.roles:
            assert role.bullets, (entry["file"], role.label)
            for bullet in role.bullets:
                assert not any(r["company"] in bullet.text for r in entry["work_history"]), (
                    entry["file"],
                    bullet.text,
                )
