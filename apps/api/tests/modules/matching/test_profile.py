import uuid
from decimal import Decimal

from app.modules.jobs.models import EmploymentType, RemoteType
from app.modules.matching.filters import JobCriteria
from app.modules.matching.profile import candidate_profile, job_section, scrub
from app.modules.matching.scoring import CandidateFacts, Role, score


def test_scrub_removes_identifying_and_protected_details():
    text = (
        "Mrs. Maria Lopez-Garcia (maria@example.com, +1 (512) 555-0199, linkedin.com/in/maria) "
        "is a nurse; she led her unit. Mother of two, 45 years old, born in 1980. "
        "See https://maria.dev for more."
    )
    result = scrub(text, ["maria", "lopez-garcia"])
    for leaked in ("Maria", "Lopez", "maria@", "555-0199", "linkedin", "https", "Mrs",
                   "she", "her ", "Mother", "45 years", "1980"):  # fmt: skip
        assert leaked.lower() not in result.lower(), leaked
    assert "they led their unit" in result
    assert "the candidate" in result


def test_scrub_keeps_ordinary_words():
    assert scrub("Single sign-on with Okta; Johnson & Johnson client", ["jane"]) == (
        "Single sign-on with Okta; Johnson & Johnson client"
    )


def _criteria() -> JobCriteria:
    return JobCriteria(
        job_id=uuid.uuid4(),
        title="ICU Registered Nurse",
        must_have=("RN license", "ICU experience", "BLS certification"),
        nice_to_have=("Epic",),
        min_years=Decimal(2),
        city="Atlanta",
        state="GA",
        country="US",
        remote_type=RemoteType.ONSITE,
        employment_type=EmploymentType.CONTRACT,
        pay_ceiling=Decimal(64),
        bill_rate=None,
        rate_unit=None,
        work_auth_allowed=("us_citizen",),
        description="13-week ICU contract at a Level I trauma center.",
    )


def test_the_profile_shows_skills_and_roles_but_no_personal_details():
    facts = CandidateFacts(
        id=uuid.uuid4(),
        title="CVICU Nurse",
        years=Decimal("6.5"),
        skills=["BLS", "ACLS", "Epic"],
        summary="Priya Raman is an ICU nurse. She precepts new grads.",
        city="Atlanta",
        state="GA",
        roles=[
            Role("CVICU Nurse", "Grady Health", 4.2, True),
            Role("Staff RN", "Piedmont", None, False),
        ],
        education=["BSN in Nursing"],
        certifications=["CCRN"],
        resume_text="Priya Raman, priya@example.com, 404-555-0101, Atlanta GA",
    )
    rule = score(_criteria(), facts)
    text = candidate_profile("c01", facts, rule, ["priya", "raman"])
    assert text.startswith('<candidate key="c01">')
    expected = [
        "CVICU Nurse at Grady Health (4.2 yrs, current)",
        "Skills: BLS, ACLS, Epic",
        "Total experience: 6.5 years",
        "Certifications: CCRN",
        # The titles show the RN and ICU experience.
        "Requirements found in their resume or skills: RN license, ICU experience, BLS",
    ]
    for line in expected:
        assert line in text, line
    for leaked in ("Priya", "Raman", "priya@", "404-555", "Atlanta", "GA", "She ", "us_citizen"):
        assert leaked not in text, leaked


def test_the_job_section_lists_the_requirements():
    text = job_section(_criteria())
    assert "Must-have requirements: RN license; ICU experience; BLS certification" in text
    assert "Minimum experience: 2 years" in text
    assert "13-week ICU contract" in text
