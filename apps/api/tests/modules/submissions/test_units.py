"""Pure helpers: end client keys, where to apply, and matching a page to its posting."""

import uuid

import pytest

from app.modules.extension.service import posting_key
from app.modules.jobs.models import ApplyMethod
from app.modules.submissions.duplicates import Sent, end_client_key
from app.modules.submissions.emails import rate_text
from app.modules.submissions.requirement import apply_target, safe_url, site_name


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Bank of America, N.A.", "bank of america"),
        ("The Home Depot", "Home Depot Inc."),
        ("Acme Corporation", "ACME corp"),
        ("Wells Fargo & Company", "Wells Fargo"),
        ("Capgemini America L.L.C.", "Capgemini America"),
    ],
)
def test_the_same_client_written_differently_has_one_key(a, b):
    assert end_client_key(a) == end_client_key(b) is not None


@pytest.mark.parametrize("name", [None, "", "  ", "Confidential", "End Client", "N/A", "TBD"])
def test_placeholders_are_not_a_client(name):
    assert end_client_key(name) is None


def test_different_clients_differ():
    assert end_client_key("Bank of America") != end_client_key("Bank of the West")


@pytest.mark.parametrize(
    ("url", "site"),
    [
        ("https://www.dice.com/job-detail/abc", "Dice"),
        ("https://www.linkedin.com/jobs/view/4012345678", "LinkedIn"),
        ("https://boards.greenhouse.io/acme/jobs/4012345", "Greenhouse"),
        ("https://acme.wd5.myworkdayjobs.com/en-US/careers/job/123", "Workday"),
        ("https://careers.acme.example/jobs/9", "careers.acme.example"),
        ("javascript:alert(1)", None),
        ("ftp://files.example/job", None),
        (None, None),
    ],
)
def test_site_names(url, site):
    assert site_name(url) == site


def test_only_http_links_are_kept():
    assert safe_url(" https://x.example/a ") == "https://x.example/a"
    assert safe_url("data:text/html,<script>") is None
    assert safe_url("https://") is None


def test_apply_targets():
    assert apply_target(ApplyMethod.EMAIL, "https://x.example").label == "Email vendor"
    linkedin = apply_target(ApplyMethod.EASY_APPLY, "https://www.linkedin.com/jobs/view/1")
    assert (linkedin.label, linkedin.url) == (
        "Apply on LinkedIn",
        "https://www.linkedin.com/jobs/view/1",
    )
    manual = apply_target(ApplyMethod.UNKNOWN, None)
    assert (manual.label, manual.url) == ("Record application", None)


@pytest.mark.parametrize(
    ("page", "posting"),
    [
        (
            "https://www.dice.com/job-applications/1a2b3c4d-0000-4000-8000-000000000001/wizard",
            "https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000001?searchlink=x",
        ),
        (
            "https://job-boards.greenhouse.io/acme/jobs/4012345#app",
            "https://boards.greenhouse.io/acme/jobs/4012345",
        ),
        (
            "https://careers.acme.example/open-roles?gh_jid=4012345",
            "https://boards.greenhouse.io/acme/jobs/4012345",
        ),
        (
            "https://www.indeed.com/viewjob?jk=0123456789abcdef&from=serp",
            "https://www.indeed.com/viewjob?jk=0123456789abcdef",
        ),
        ("https://jobs.example/roles/java-lead/", "https://jobs.example/roles/java-lead"),
    ],
)
def test_a_page_matches_its_posting(page, posting):
    assert posting_key(page) == posting_key(posting) is not None


def test_different_postings_do_not_match():
    assert posting_key("https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000001") != (
        posting_key("https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000002")
    )
    assert posting_key("javascript:void(0)") is None


def test_rates_read_naturally():
    from decimal import Decimal

    assert rate_text(Decimal("65.00"), "hour") == "$65/hr"
    assert rate_text(Decimal("65.50"), "hour") == "$65.50/hr"
    assert rate_text(Decimal("120000"), "year") == "$120,000/yr"
    assert rate_text(None, "hour") is None


def test_sent_blocks_the_same_job_group_or_end_client_and_nothing_else():
    job, group, other = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    sent = Sent(frozenset({job}), frozenset({group}), frozenset({"acmebank"}))

    assert sent.blocks(job, None, None)
    assert sent.blocks(other, group, None)
    assert sent.blocks(other, None, "acmebank")
    assert not sent.blocks(other, None, None)
    assert not sent.blocks(other, uuid.uuid4(), "northwind")
    assert not Sent().blocks(job, group, "acmebank")


def test_sent_blocks_the_same_agency_client_record_whatever_its_end_client_key():
    client, job = uuid.uuid4(), uuid.uuid4()
    sent = Sent(frozenset({job}), client_ids=frozenset({client}))

    assert sent.blocks(uuid.uuid4(), None, "fin partners", client)
    assert not sent.blocks(uuid.uuid4(), None, "fin partners", uuid.uuid4())
    assert not sent.blocks(uuid.uuid4(), None, "fin partners")
