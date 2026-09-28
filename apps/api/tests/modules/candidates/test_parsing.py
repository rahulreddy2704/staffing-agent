from datetime import date
from decimal import Decimal

import pytest

from app.ai.prompts import load_prompt
from app.modules.candidates import parsing
from app.modules.candidates.models import WorkAuthorization
from app.modules.candidates.parsing import ParsedCertification, ParsedJob, ParsedLocation
from tests.modules.candidates.helpers import parsed_resume, resume_text

TODAY = date(2026, 9, 27)


def job(start: str | None, end: str | None, *, current: bool = False) -> ParsedJob:
    return ParsedJob(
        title="Engineer",
        company="Acme",
        location=None,
        start_date=start,
        end_date=end,
        is_current=current,
    )


def test_values_found_in_the_resume_are_kept():
    parsed = parsed_resume(
        work_authorization="h1b", work_authorization_statement="Visa status: H-1B"
    )
    grounded, dropped = parsing.ground(parsed, resume_text(parsed))
    assert dropped == []
    assert grounded == parsed


def test_invented_values_are_dropped():
    """Rule 6: nothing the resume doesn't say survives, whatever the model returns."""
    real = parsed_resume()
    text = resume_text(real)
    invented = real.model_copy(
        update={
            "emails": [*real.emails, "made.up@example.com"],
            "skills": [*real.skills, "Kubernetes"],
            "summary": "A visionary leader with 20 years at Google.",
            "work_authorization": "us_citizen",
            "work_authorization_statement": "US citizen",
            "work_history": [
                *real.work_history,
                ParsedJob(
                    title="Staff Engineer",
                    company="Google",
                    location=None,
                    start_date="2010-01",
                    end_date="2017-12",
                    is_current=False,
                ),
            ],
            "certifications": [
                ParsedCertification(
                    name="AWS Certified Solutions Architect", issuer=None, year=None
                )
            ],
        }
    )
    grounded, dropped = parsing.ground(invented, text)
    assert grounded.emails == real.emails
    assert grounded.skills == real.skills
    assert grounded.summary is None
    assert grounded.work_authorization is None
    assert [j.company for j in grounded.work_history] == ["Northwind Labs", "Contoso Systems"]
    assert grounded.certifications == []
    assert set(dropped) >= {
        "emails",
        "skills",
        "summary",
        "work_authorization",
        "work_history.company",
        "certifications.name",
    }


def test_grounding_tolerates_pdf_spacing_hyphenation_and_name_order():
    parsed = parsed_resume(full_name="Jane Doe", skills=["Kubernetes", "Node.js"])
    text = (
        "DOE, JANE\njane@example.com\n(512) 555-0142\nSkills: Kuber-\nnetes, NodeJS\nNorthwindLabs"
    )
    grounded, _ = parsing.ground(parsed, text)
    assert grounded.full_name == "Jane Doe"
    assert grounded.skills == ["Kubernetes", "Node.js"]
    assert grounded.phones == ["(512) 555-0142"]


def test_a_state_code_is_kept_when_the_resume_spells_out_the_state():
    parsed = parsed_resume(location=ParsedLocation(city="Austin", state="TX", country="US"))
    grounded, _ = parsing.ground(parsed, "Jane Doe\nAustin, Texas\n")
    assert grounded.location.state == "TX"
    grounded, dropped = parsing.ground(parsed, "Jane Doe\nAustin\n")
    assert grounded.location.state is None and "location.state" in dropped


def test_years_of_experience_merges_overlaps_and_counts_current_roles():
    jobs = [
        job("2020-01", "2021-12"),
        job("2021-06", "2022-12"),  # overlaps the first
        job("2024-01", None, current=True),
    ]
    # Jan 2020 - Dec 2022 (36 months) + Jan 2024 - Sep 2026 (33 months) = 69 months
    assert parsing.years_of_experience(jobs, TODAY) == Decimal("5.8")


def test_years_of_experience_handles_year_only_and_undated_roles():
    assert parsing.years_of_experience([job("2015", "2018")], TODAY) == Decimal("3.1")
    assert parsing.years_of_experience([job(None, "2018"), job("2019", None)], TODAY) is None


def test_unreadable_dates_become_none_instead_of_failing_the_parse():
    parsed = job("March 2020", "2021-13")
    assert (parsed.start_date, parsed.end_date) == (None, "2021")


def test_candidate_fields_are_normalized():
    parsed = parsed_resume(
        full_name="José Hernández",
        emails=["Jose.H@Example.com"],
        phones=["512.555.0199"],
        linkedin_url="https://www.linkedin.com/in/JoseH/",
        skills=["Python", "python", "SQL"],
        work_authorization="green_card",
    )
    fields = parsing.candidate_fields(parsed, TODAY)
    assert fields["name_key"] == "hernandez jose"
    assert fields["emails"] == ["jose.h@example.com"]
    assert fields["phones"] == ["+15125550199"]
    assert fields["linkedin_url"] == "linkedin.com/in/joseh"
    assert fields["skills"] == ["Python", "SQL"]
    assert fields["work_authorization"] is WorkAuthorization.GREEN_CARD
    assert fields["years_experience"] == Decimal("8.8")  # Jan 2018 - Sep 2026, no gap


def test_stated_years_are_used_only_without_dated_roles():
    parsed = parsed_resume(work_history=[], stated_years_experience=12)
    assert parsing.candidate_fields(parsed, TODAY)["years_experience"] == Decimal("12.0")


def test_call_llm_uses_the_versioned_prompt_and_grounds_the_result(llm):
    parsed = parsed_resume()
    llm.handler = lambda text: parsed.model_copy(update={"skills": ["Python", "Invented"]})
    result = parsing.call_llm(resume_text(parsed))
    assert result.prompt_id == "resume_parse@v1"
    assert result.resume.skills == ["Python"]
    assert result.dropped == ["skills"]
    call = llm.calls[0]
    assert call["schema"] is parsing.ParsedResume
    assert call["text"].startswith("<resume>\n") and call["text"].endswith("\n</resume>")
    assert call["system"].name == "resume_parse"


def test_a_resume_without_a_name_is_an_error(llm):
    llm.handler = lambda text: parsed_resume(full_name="Nobody Here")
    with pytest.raises(parsing.ResumeParseError, match="name"):
        parsing.call_llm("jane@example.com\nPython developer")


def test_the_schema_and_prompt_keep_protected_attributes_out():
    """Rule 7: the parse can't carry age, date of birth, gender, photos or similar."""
    fields = set(parsing.ParsedResume.model_fields)
    for banned in ("age", "date_of_birth", "dob", "gender", "photo", "race", "nationality"):
        assert banned not in fields
    prompt = load_prompt("resume_parse")
    assert "Do not extract date of birth, age, gender" in prompt.text
    assert "never add experience" in prompt.text


def test_employer_keys_come_from_the_stored_parse():
    stored = parsed_resume().model_dump(mode="json")
    assert parsing.employer_keys(stored) == {"northwindlabs", "contososystems"}
    assert parsing.employer_keys(None) == set()
