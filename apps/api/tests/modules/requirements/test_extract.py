"""Vendor, contact, end client, apply method and link, read from the posting."""

import json
from pathlib import Path

import pytest

from app.modules.requirements import extract

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "requirements"

EMAIL = """Subject: Sr. Java Developer - Charlotte, NC (Hybrid) - C2C

Hi Partner,

Job Title: Sr. Java Developer
Location: Charlotte, NC (Hybrid - 3 days onsite)
End Client: Harrowgate Financial Services
Rate: $68/hr C2C

Please share resumes to jobs@rivulettech.example.

Thanks & Regards,
Srikanth Bollu
Technical Recruiter
Rivulet Tech Solutions
Email: srikanth.b@rivulettech.example
"""


def test_a_vendor_email():
    found = extract.details(EMAIL)
    assert found.contact_email == "jobs@rivulettech.example"
    assert found.contact_name == "Srikanth Bollu"
    assert found.vendor_company == "Rivulet Tech Solutions"
    assert found.vendor_domain == "rivulettech.example"
    assert found.end_client == "Harrowgate Financial Services"
    assert found.apply_method == "email"
    assert found.posting_url is None


def test_the_sender_of_a_vendor_email_is_the_contact_when_the_text_names_none():
    found = extract.details(
        "Java Developer, remote. Reply with your consultant's resume.",
        sender_email="Priya@Crestline-IT.example",
        sender_name="Priya Raman",
    )
    assert (found.contact_email, found.contact_name) == (
        "priya@crestline-it.example",
        "Priya Raman",
    )
    assert found.vendor_domain == "crestline-it.example"
    assert found.vendor_company == "Crestline It"  # from the domain, until a recruiter renames it
    assert found.apply_method == "email"


def test_free_mail_never_names_a_vendor():
    found = extract.details("Java Developer. Send resumes to sai.recruits@gmail.com")
    assert found.contact_email == "sai.recruits@gmail.com"
    assert (found.vendor_domain, found.vendor_company) == (None, None)
    assert extract.email_domain("x@yahoo.com") is None


def test_no_reply_and_unsubscribe_addresses_are_not_contacts():
    text = "Java Developer. To unsubscribe email unsubscribe@vendor.example"
    assert extract.contact_email(text, None) is None


@pytest.mark.parametrize(
    ("text", "method"),
    [
        ("Apply at https://careers.example/jobs/123", "portal"),
        (
            "Apply at https://careers.example/jobs/123\nQuestions? Email ana@vendor.example",
            "portal",
        ),
        (
            "We do not accept resumes by email. Submit through our supplier portal:\n"
            "https://suppliers.example/req/77",
            "portal",
        ),
        ("Send resumes to ana@vendor.example", "email"),
        ("Java Developer, Dallas TX. 12 months.", "unknown"),
    ],
)
def test_apply_method(text, method):
    assert extract.details(text).apply_method == method


def test_easy_apply_comes_from_the_source():
    assert extract.details("Java Developer", easy_apply=True).apply_method == "easy_apply"


def test_a_given_link_wins_and_noise_links_are_skipped():
    text = "Unsubscribe: https://mail.example/unsubscribe?id=1\nJob: https://jobs.example/42"
    assert extract.posting_url(text, None) == "https://jobs.example/42"
    assert extract.posting_url(text, "https://board.example/9") == "https://board.example/9"


@pytest.mark.parametrize(
    ("text", "client"),
    [
        ("End Client: Marrowind Insurance Group", "Marrowind Insurance Group"),
        ("Client: Bank of America", "Bank of America"),
        ("Location: Dallas | Client: Acme Freight | Rate: DOE", "Acme Freight"),
        ("Client: Confidential", None),
        ("Client: Will share on call", None),
        ("Client: Federal agency (name shared at interview)", None),
        ("Implementation Partner: Globex Consulting", None),
    ],
)
def test_end_client(text, client):
    assert extract.end_client(text) == client


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("Job Title: Sr. Java Developer\nLocation: Remote", "Sr. Java Developer"),
        ("Subject: Urgent Requirement: SAP MM Consultant - Houston, TX - C2C", "SAP MM Consultant"),
        ("Subject: Senior Java Developer || Hybrid Charlotte, NC", "Senior Java Developer"),
        ("Hi Partner, please find the details below.", None),
    ],
)
def test_posting_title(text, title):
    assert extract.posting_title(text) == title


@pytest.mark.parametrize(
    ("text", "place"),
    [
        ("Location: Charlotte, NC (Hybrid - 3 days onsite)", ("Charlotte", "NC")),
        ("Location: Hybrid - Charlotte, NC", ("Charlotte", "NC")),
        ("Location: Remote", (None, None)),
        ("Location: Jersey City, New Jersey", ("Jersey City", "NJ")),
    ],
)
def test_posting_location(text, place):
    assert extract.posting_location(text) == place


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("Location: Remote", "remote"),
        ("Location: Charlotte, NC (Hybrid - 3 days onsite)", "hybrid"),
        ("Location: Onsite Nashville, TN", "onsite"),
        ("Location: Dallas, TX", None),
        ("Remote work possible", None),  # not the Location line
    ],
)
def test_posting_remote_type(text, kind):
    assert extract.posting_remote_type(text) == kind


def test_the_labelled_set():
    labels = json.loads((FIXTURES / "labels.json").read_text(encoding="utf-8"))
    wrong: dict[str, list[str]] = {"end_client": [], "vendor_contact_email": [], "apply_method": []}
    for label in labels:
        found = extract.details((FIXTURES / label["file"]).read_text(encoding="utf-8"))
        got = {
            "end_client": found.end_client,
            "vendor_contact_email": found.contact_email,
            "apply_method": found.apply_method,
        }
        for name, value in got.items():
            if value != label[name]:
                wrong[name].append(label["file"])
    for name, files in wrong.items():
        assert (len(labels) - len(files)) / len(labels) >= 0.9, (name, files)
