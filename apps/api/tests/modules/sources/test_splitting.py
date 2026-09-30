"""Splitting vendor emails into one text per requirement, on the labelled fixture set."""

import pytest

from app.modules.sources.splitting import clean_lines, split_email
from app.modules.sources.vendor_email import read_email, subject_title
from tests.modules.sources.vendor_emails import CASES, Case, build

REQUIREMENT_CASES = [case for case in CASES if case.skip is None]
SKIPPED_CASES = [case for case in CASES if case.skip is not None]


def _bodies(case: Case) -> tuple[list[str | None], list[str]]:
    email = read_email(build(case))
    assert email.skip_reason is None, email.skip_reason
    result = split_email(email.text, email.html)
    bodies = [
        "\n\n".join(part for part in (result.preamble, req.text, result.footer) if part)
        for req in result.requirements
    ]
    return [req.title for req in result.requirements], bodies


def test_the_fixture_set_covers_single_multi_and_skipped_emails():
    multi = [case for case in REQUIREMENT_CASES if len(case.titles) > 1]
    assert len(CASES) >= 24
    assert len(multi) >= 12
    assert len(SKIPPED_CASES) >= 3


@pytest.mark.parametrize("case", REQUIREMENT_CASES, ids=lambda case: case.name)
def test_each_email_splits_into_its_labelled_requirements(case):
    titles, bodies = _bodies(case)
    assert titles == case.titles
    for index, snippets in case.contains.items():
        for snippet in snippets:
            assert snippet in bodies[index], (index, snippet)
    for snippet in case.excludes:
        assert all(snippet not in body for body in bodies), snippet


@pytest.mark.parametrize("case", SKIPPED_CASES, ids=lambda case: case.name)
def test_automatic_and_empty_messages_are_skipped(case):
    assert read_email(build(case)).skip_reason == case.skip


def test_each_part_keeps_only_its_own_requirement():
    case = next(case for case in CASES if case.name == "fields_three")
    _, bodies = _bodies(case)
    assert "Charlotte, NC" in bodies[0] and "Austin, TX" not in bodies[0]
    assert "Austin, TX" in bodies[2] and "Charlotte, NC" not in bodies[2]


def test_splitting_never_rewrites_text():
    for case in REQUIREMENT_CASES:
        email = read_email(build(case))
        result = split_email(email.text, email.html)
        if result.rule in ("fields", "numbered", "separators"):
            source = "\n".join(clean_lines(email.text))
            for requirement in result.requirements:
                assert requirement.text in source, case.name


def test_a_reply_drops_the_quoted_thread_but_a_forward_keeps_the_message():
    reply = "New requirement text. " * 12 + "\n\nOn Mon, Sep 28, 2026 at 9 AM Ann wrote:\nold req"
    assert "old req" not in "\n".join(clean_lines(reply))
    forward = (
        "FYI\n\n---------- Forwarded message ---------\nFrom: A <a@x.example>\n"
        "Date: Mon\nSubject: Req\nTo: B <b@x.example>\n\nJob Title: Java Developer"
    )
    lines = clean_lines(forward)
    assert "Job Title: Java Developer" in lines
    assert not any(line.startswith(("From:", "Date:")) for line in lines)


def test_too_many_requirements_are_capped():
    text = "\n\n".join(
        f"Job Title: Developer {n}\nLocation: Remote\nDuration: 6 Months" for n in range(40)
    )
    assert len(split_email(text).requirements) == 30


@pytest.mark.parametrize(
    "subject,title",
    [
        (
            "Urgent Requirement: Java Developer - Dallas, TX (C2C)",
            "Java Developer - Dallas, TX (C2C)",
        ),
        ("RE: FW: Need: Senior Python Developer | Remote", "Senior Python Developer | Remote"),
        ("[External] Req - Data Engineer", "Data Engineer"),
        ("Scrum Master, Austin TX", "Scrum Master, Austin TX"),
        ("", None),
        (None, None),
    ],
)
def test_a_title_comes_from_the_subject_when_the_email_has_no_label(subject, title):
    assert subject_title(subject) == title
