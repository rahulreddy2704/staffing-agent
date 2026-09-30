"""The C2C classifier: tax terms, visas and third parties, from stock vendor phrases.

The fixture test runs 50 labelled postings (tests/fixtures/requirements, written and labelled
separately from the rules). Done-when: C2C correct on at least 90%, and visa restrictions
captured correctly.
"""

import json
from pathlib import Path

import pytest

from app.modules.requirements.classifier import VERSION, classify

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "requirements"


def terms(text: str) -> tuple:
    r = classify(text)
    return r.c2c_allowed, r.tax_terms, r.work_auth_allowed, r.work_auth_blocked


@pytest.mark.parametrize(
    ("text", "c2c", "tax_terms"),
    [
        ("Subject: Java Developer - Remote - C2C", True, ["c2c"]),
        ("Rate: $65/hr on Corp-to-Corp", True, ["c2c"]),
        ("Tax Terms: C2C/W2", True, ["c2c", "w2"]),
        ("Rate: $55/hr W2 or $65/hr C2C", True, ["c2c", "w2"]),
        ("No C2C, W2 only", False, ["w2"]),
        ("C2C not allowed for this role", False, []),
        ("C2C: No", False, []),
        ("Can't do C2C on this one", False, []),
        ("W2 / 1099 only", False, ["1099", "w2"]),
        ("Employment Type: Contract - W2", False, ["w2"]),
        ("Full time employment with benefits. Direct hire.", False, []),
        ("Contract to hire (C2H), 6 months", None, []),
        ("Duration: 12+ months. Rate: DOE", None, []),
        ("Employment Type: Contract - Independent", False, ["1099"]),
    ],
)
def test_tax_terms_and_the_c2c_verdict(text, c2c, tax_terms):
    result = classify(text)
    assert (result.c2c_allowed, result.tax_terms) == (c2c, tax_terms)


def test_the_body_overrules_the_subject_line():
    text = "Subject: Tableau Developer - W2 Only\n\nUpdate: the client approved C2C. W2 or C2C."
    assert classify(text).c2c_allowed is True
    text = "Subject: Java Developer - C2C\n\nFor this role: W2 only."
    result = classify(text)
    assert (result.c2c_allowed, result.tax_terms) == (False, ["w2"])


def test_a_retraction_is_not_a_term():
    text = 'Both W2 and C2C are fine - please ignore the "W2 Only" in the subject line'
    assert classify(text).tax_terms == ["c2c", "w2"]


@pytest.mark.parametrize(
    ("text", "allowed", "blocked"),
    [
        ("USC/GC only. No H1B.", ["green_card", "us_citizen"], ["h1b"]),
        ("Visa: USC, GC", ["green_card", "us_citizen"], []),
        ("GC/USC/GC-EAD/H4-EAD", ["gc_ead", "green_card", "h4_ead", "us_citizen"], []),
        ("USC and GC holders only", ["green_card", "us_citizen"], []),
        ("Only U.S. citizens and green card holders", ["green_card", "us_citizen"], []),
        ("Must be a US citizen (security clearance)", ["us_citizen"], []),
        ("No OPT/CPT. H1B transfer OK", [], ["cpt", "opt_ead"]),
        ("No H-1B transfers", [], ["h1b"]),
        ("Any visa except H1B", [], ["h1b"]),
        ("OPT/CPT/H1B fine", [], []),
        ("Visa independent candidates only", [], ["h1b"]),
        ("Candidates who require sponsorship need not apply", [], ["h1b"]),
        ("No STEM OPT", [], ["stem_opt_ead"]),
    ],
)
def test_visa_restrictions(text, allowed, blocked):
    result = classify(text)
    assert (result.work_auth_allowed, result.work_auth_blocked) == (allowed, blocked)


@pytest.mark.parametrize(
    "text",
    [
        "Onsite Nashville, TN. Contract 12 months",  # Tennessee, not the TN visa
        "JVM tuning, GC optimization and heap analysis",  # garbage collection
        "To opt out of these emails reply REMOVE",
        "CPT and ICD-10 coding experience",  # medical coding
        "Level L2 support engineer",
    ],
)
def test_ambiguous_tokens_are_not_visas_outside_a_visa_context(text):
    result = classify(text)
    assert (result.work_auth_allowed, result.work_auth_blocked) == ([], [])


def test_the_tn_visa_counts_in_a_visa_list():
    assert classify("Visa: USC/GC/TN only").work_auth_allowed == [
        "green_card",
        "tn",
        "us_citizen",
    ]


@pytest.mark.parametrize(
    ("text", "third_party"),
    [
        ("No third party candidates please", False),
        ("No layers, direct vendors only", False),
        ("No C2C/3rd party", False),
        ("Direct candidates only", False),
        ("Third party OK", True),
        ("Service layer and data layer design", None),
        ("Contract role", None),
    ],
)
def test_third_parties(text, third_party):
    assert classify(text).third_party_ok is third_party


def test_every_verdict_cites_the_text_it_came_from():
    text = "Job: Java Developer\nTax Terms: C2C only\nVisa: USC/GC. No H1B\nNo third party"
    result = classify(text)
    assert result.c2c_confidence == 0.95
    cited = {e.field: e.text for e in result.evidence}
    assert cited["tax_terms"] == "Tax Terms: C2C only"
    assert cited["work_auth_allowed"] == "Visa: USC/GC"
    assert cited["work_auth_blocked"] == "No H1B"
    assert cited["third_party_ok"] == "No third party"
    for item in result.evidence:
        assert item.text in text
    stored = result.as_json()
    assert stored["version"] == VERSION and len(stored["evidence"]) == len(result.evidence)


def test_nothing_is_decided_from_text_that_is_not_there():
    result = classify("Senior Java Developer, Dallas TX. Spring Boot, Kafka, AWS.")
    assert (result.c2c_allowed, result.c2c_confidence) == (None, None)
    assert (result.tax_terms, result.work_auth_allowed, result.work_auth_blocked) == ([], [], [])
    assert result.third_party_ok is None and result.evidence == []


def test_emails_and_links_are_not_read_as_terms():
    text = "Send resumes to c2c.desk@vendor.example or apply at https://jobs.example/w2-roles"
    assert terms(text) == (None, [], [], [])


# --- The labelled set -----------------------------------------------------------------------


def _labelled() -> list[tuple[dict, str]]:
    labels = json.loads((FIXTURES / "labels.json").read_text(encoding="utf-8"))
    return [(label, (FIXTURES / label["file"]).read_text(encoding="utf-8")) for label in labels]


def _verdict(c2c: bool | None) -> str:
    return {True: "c2c", False: "not_c2c", None: "unknown"}[c2c]


def test_the_labelled_set_has_fifty_postings_of_every_kind():
    labels = [label for label, _ in _labelled()]
    assert len(labels) == 50
    mix = {kind: sum(label["c2c"] == kind for label in labels) for kind in ("c2c", "not_c2c")}
    assert mix["c2c"] >= 20 and mix["not_c2c"] >= 10


def test_c2c_classification_is_at_least_90_percent_correct_on_50_postings():
    """Done-when: on 50 labelled postings, C2C classification is at least 90% correct."""
    rows = _labelled()
    wrong = [
        label["file"]
        for label, text in rows
        if _verdict(classify(text).c2c_allowed) != label["c2c"]
    ]
    assert (len(rows) - len(wrong)) / len(rows) >= 0.9, wrong


def test_tax_terms_match_the_labels():
    rows = _labelled()
    wrong = [
        label["file"] for label, text in rows if classify(text).tax_terms != label["tax_terms"]
    ]
    assert (len(rows) - len(wrong)) / len(rows) >= 0.9, wrong


def test_visa_restrictions_are_captured_correctly_on_the_labelled_set():
    """Done-when: visa restrictions are captured correctly on a labelled test set. Both lists
    must match exactly for a posting to count."""
    rows = _labelled()
    wrong = []
    for label, text in rows:
        result = classify(text)
        if (result.work_auth_allowed, result.work_auth_blocked) != (
            label["visa_allowed"],
            label["visa_blocked"],
        ):
            wrong.append(label["file"])
    assert (len(rows) - len(wrong)) / len(rows) >= 0.9, wrong


def test_third_party_flags_match_the_labels():
    rows = _labelled()
    wrong = [
        label["file"]
        for label, text in rows
        if classify(text).third_party_ok is not label["third_party_ok"]
    ]
    assert (len(rows) - len(wrong)) / len(rows) >= 0.9, wrong
