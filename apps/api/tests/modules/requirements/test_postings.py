"""A raw posting as requirement intake: the text the classifier reads, and the source's facts."""

import uuid
from datetime import UTC, datetime

from app.modules.requirements.postings import job_source, posting_in
from app.modules.sources.models import AdapterKind, RawPosting


def raw(**fields) -> RawPosting:
    values = {
        "id": uuid.uuid4(),
        "source_id": uuid.uuid4(),
        "external_id": "x-1",
        "body": "Java Developer needed. Spring Boot, Kafka.",
        "raw": {},
        "posted_at": datetime(2026, 9, 29, tzinfo=UTC),
    }
    return RawPosting(**(values | fields))


def test_a_vendor_email_keeps_its_subject_and_sender():
    posting = posting_in(
        raw(
            raw={"subject": "Java Developer - Remote - C2C"},
            sender_email="priya@crestline.example",
            sender_name="Priya Raman",
            title="Java Developer",
        ),
        AdapterKind.EMAIL_INBOX,
    )
    assert posting.text.startswith("Subject: Java Developer - Remote - C2C\n\n")
    assert (posting.sender_email, posting.sender_name) == ("priya@crestline.example", "Priya Raman")
    assert posting.easy_apply is False and posting.posting_url is None
    assert job_source(AdapterKind.EMAIL_INBOX) == "inbox"


def test_an_email_without_a_subject_is_just_its_body():
    assert (
        posting_in(raw(), AdapterKind.EMAIL_INBOX).text
        == "Java Developer needed. Spring Boot, Kafka."
    )


def test_a_dice_posting_gets_the_boards_fields_as_labelled_lines():
    posting = posting_in(
        raw(
            title="Java Developer",
            company="Prime Vendor Inc",
            location_text="Dallas, TX",
            url="https://www.dice.com/job-detail/d-1",
            raw={"employment_type": "THIRD_PARTY", "easy_apply": True, "is_remote": True},
        ),
        AdapterKind.DICE,
    )
    assert posting.text.splitlines()[:4] == [
        "Job Title: Java Developer",
        "Company: Prime Vendor Inc",
        "Location: Dallas, TX",
        "Employment Type: C2C (Dice: Third Party)",
    ]
    assert posting.text.endswith("Java Developer needed. Spring Boot, Kafka.")
    assert (posting.company, posting.posting_url) == (
        "Prime Vendor Inc",
        "https://www.dice.com/job-detail/d-1",
    )
    assert posting.easy_apply is True and posting.remote == "remote"
    assert job_source(AdapterKind.DICE) == "board"


def test_unknown_dice_employment_types_are_kept_as_written():
    posting = posting_in(raw(raw={"employment_type": "SOMETHING_NEW"}), AdapterKind.DICE)
    assert "Employment Type: SOMETHING_NEW" in posting.text


def test_theirstack_employment_statuses_and_hybrid():
    posting = posting_in(
        raw(title="Data Engineer", raw={"employment_statuses": ["contract"], "hybrid": True}),
        AdapterKind.INDEED,
    )
    assert "Employment Type: contract" in posting.text
    assert posting.remote == "hybrid"
