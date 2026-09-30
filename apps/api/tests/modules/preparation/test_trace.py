"""trace.check(): a tailored line must trace to the base resume (rule 14)."""

import pytest

from app.modules.preparation.trace import Evidence, check, years_numbers

SOURCE = Evidence(
    "Developed payment microservices in Java and Spring Boot handling 2 million transactions "
    "a day.\nJava Developer\nFirst Harbor Bank"
)
VOCABULARY = ["Java", "Spring Boot", "Kafka", "AWS", "Docker"]


@pytest.mark.parametrize(
    "rewrite",
    [
        "Developed Java and Spring Boot payment microservices handling 2 million transactions a day.",  # noqa: E501
        "Built payment microservices in Java and Spring Boot that handle 2 million daily transactions.",  # noqa: E501
        "Handled 2 million transactions a day in payment microservices developed with Spring Boot.",
    ],
)
def test_rewording_passes(rewrite):
    assert check(rewrite, SOURCE, vocabulary=VOCABULARY) is None


@pytest.mark.parametrize(
    ("rewrite", "reason"),
    [
        # An invented skill the job asks for.
        ("Developed payment microservices in Java, Spring Boot and Kafka for 2 million "
         "transactions.", '"Kafka"'),
        # An invented tool the vocabulary doesn't know: caught as a name.
        ("Developed payment microservices in Java and Spring Boot on Kubernetes for 2 million "
         "transactions a day.", '"Kubernetes"'),
        # An invented employer.
        ("Developed payment microservices in Java and Spring Boot at Goldman Sachs.", '"Goldman"'),
        # A changed number.
        ("Developed payment microservices in Java and Spring Boot handling 5 million transactions.",
         '"5"'),
        # An invented date.
        ("Developed payment microservices in Java and Spring Boot since 2015.", '"2015"'),
        # An invented certification.
        ("Certified developer of payment microservices in Java and Spring Boot.", "certified"),
        # Inflated seniority.
        ("Led development of payment microservices in Java and Spring Boot.", '"led"'),
        ("Senior engineer on payment microservices in Java and Spring Boot.", '"senior"'),
        # Something new, in plain words.
        ("Mentored junior colleagues and presented quarterly roadmaps to executives.", "mentored"),
        ("Partnered with product owners on quarterly planning and customer interviews.",
         "Too little"),
    ],
)  # fmt: skip
def test_additions_are_refused_with_the_reason(rewrite, reason):
    result = check(rewrite, SOURCE, vocabulary=VOCABULARY)
    assert result is not None and reason in result, result


def test_a_claim_the_source_makes_can_be_kept():
    source = Evidence("Led a team of 4 engineers building data pipelines in Python.")
    assert check("Led 4 engineers building Python data pipelines.", source) is None


def test_names_match_the_resume_ignoring_case():
    source = Evidence("wrote unit tests with junit and mockito for the payments team.")
    assert check("Wrote JUnit and Mockito unit tests for the payments team.", source) is None


def test_total_years_may_be_stated_only_as_the_whole_number():
    source = Evidence("Java developer building payment services.")
    years = years_numbers(8.7)
    assert years == {"8"}
    assert check("Java developer with 8 years building payment services.", source,
                 allowed_numbers=years) is None  # fmt: skip
    assert "10" in check("Java developer with 10 years building payment services.", source,
                         allowed_numbers=years)  # fmt: skip


def test_an_empty_line_is_refused():
    assert check("   ", SOURCE) == "The line is empty."
