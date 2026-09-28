from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.modules.candidates import normalize
from app.modules.candidates.models import CandidateStatus, RateUnit, WorkAuthorization


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Jane.Doe@Example.COM", "jane.doe@example.com"),
        ("  mailto:jane@example.com ", "jane@example.com"),
        ("not-an-email", None),
        ("jane@", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_email(raw, expected):
    assert normalize.normalize_email(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("(512) 555-0142", "+15125550142"),
        ("512.555.0142", "+15125550142"),
        ("+1 512-555-0142", "+15125550142"),
        ("1-512-555-0142", "+15125550142"),
        ("512-555-0142 ext. 23", "+15125550142"),
        ("+44 20 7946 0958", "+442079460958"),
        ("0044 20 7946 0958", "+442079460958"),
        ("555-0142", None),
        ("phone", None),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize.normalize_phone(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://www.linkedin.com/in/Jane-Doe/?utm=x", "linkedin.com/in/jane-doe"),
        ("linkedin.com/in/janedoe", "linkedin.com/in/janedoe"),
        ("uk.linkedin.com/in/jd123", "linkedin.com/in/jd123"),
        ("https://example.com/in/jane", None),
    ],
)
def test_normalize_linkedin(raw, expected):
    assert normalize.normalize_linkedin(raw) == expected


@pytest.mark.parametrize(
    "name,key",
    [
        ("John A. Smith", "smith john"),
        ("Smith, John", "smith john"),
        ("José Hernández", "hernandez jose"),
        ("Mary-Kate O'Neill Jr.", "o'neill mary-kate"),
        ("Priya K. Raman, PhD", "raman priya"),
        ("Madonna", "madonna"),
    ],
)
def test_name_key_is_surname_first_and_ignores_accents_initials_and_suffixes(name, key):
    assert normalize.name_key(name) == key


def test_skills_are_trimmed_and_deduplicated_case_insensitively():
    skills = normalize.normalize_skills([" Python ", "python", "SQL", "", None, "x" * 150])
    assert skills == ["Python", "SQL", "x" * 100]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("US Citizen", WorkAuthorization.US_CITIZEN),
        ("USC", WorkAuthorization.US_CITIZEN),
        ("Green Card", WorkAuthorization.GREEN_CARD),
        ("GC-EAD", WorkAuthorization.GC_EAD),
        ("H-1B", WorkAuthorization.H1B),
        ("H1B visa", WorkAuthorization.H1B),
        ("H4 EAD", WorkAuthorization.H4_EAD),
        ("STEM OPT", WorkAuthorization.OPT_EAD),
        ("TN", WorkAuthorization.TN),
        ("opt_ead", WorkAuthorization.OPT_EAD),
        ("Asylum pending", WorkAuthorization.OTHER),
        ("N/A", None),
        ("", None),
    ],
)
def test_parse_work_authorization(raw, expected):
    assert normalize.parse_work_authorization(raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("$65/hr", (Decimal("65.00"), RateUnit.HOUR)),
        ("85 per hour", (Decimal("85.00"), RateUnit.HOUR)),
        ("120k", (Decimal("120000.00"), RateUnit.YEAR)),
        ("$95,000", (Decimal("95000.00"), RateUnit.YEAR)),
        ("70", (Decimal("70.00"), RateUnit.HOUR)),
        ("negotiable", (None, None)),
    ],
)
def test_parse_rate(raw, expected):
    assert normalize.parse_rate(raw) == expected


def test_locations_states_and_countries():
    assert normalize.split_location("Austin, TX") == ("Austin", "TX")
    assert normalize.split_location("Austin, Texas") == ("Austin", "TX")
    assert normalize.split_location("Texas") == (None, "TX")
    assert normalize.split_location("Toronto") == ("Toronto", None)
    assert normalize.normalize_state("new york") == "NY"
    assert normalize.normalize_state("Ontario") == "Ontario"
    assert normalize.normalize_country("United States") == "US"


def test_csv_cell_parsers():
    assert normalize.parse_bool("Yes") is True
    assert normalize.parse_bool("unsubscribed") is False
    assert normalize.parse_bool("maybe") is None
    assert normalize.parse_status("Do Not Use") is CandidateStatus.DO_NOT_USE
    assert normalize.parse_status("On Assignment") is CandidateStatus.PLACED
    assert normalize.parse_datetime("03/15/2025") == datetime(2025, 3, 15, tzinfo=UTC)
    assert normalize.parse_datetime("2025-03-15") == datetime(2025, 3, 15, tzinfo=UTC)
    assert normalize.parse_datetime("someday") is None
    assert normalize.parse_years("7+ years") == Decimal("7.0")
    assert normalize.split_list("Python, SQL; AWS | Docker") == ["Python", "SQL", "AWS", "Docker"]


def test_clean_text_removes_control_and_direction_characters():
    assert normalize.clean_text("  Jane\x00 ‮Doe  ") == "Jane Doe"
    assert normalize.clean_text("   ") is None


def test_company_key_ignores_legal_suffixes():
    assert normalize.company_key("Contoso Systems, Inc.") == normalize.company_key(
        "contoso systems"
    )
