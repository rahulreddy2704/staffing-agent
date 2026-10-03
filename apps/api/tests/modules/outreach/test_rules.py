"""Pure outreach rules: templates, compliance text, keywords, quiet hours, the rules
classifier on the labelled reply set, and personal-note grounding."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.matching.scoring import RuleScore, SkillEvidence
from app.modules.outreach import compliance, rendering
from app.modules.outreach.classify import by_rules
from app.modules.outreach.models import Channel
from app.modules.outreach.personalize import NoteInput, PersonalNoteOutput, grounded

REPLIES = Path(__file__).resolve().parents[2] / "fixtures" / "outreach" / "replies.jsonl"


def test_template_problems_and_rendering():
    assert rendering.template_problems(Channel.SMS, None, "Hi {{nme}}") == [
        "Unknown variables: {{nme}}"
    ]
    assert "Add a subject." in rendering.template_problems(Channel.EMAIL, "", "Hi")
    with pytest.raises(rendering.MissingValueError):
        rendering.render("{{rate}}", {"rate": None})
    body = rendering.render("Hi {{first_name}}. {{personal_note}} Chat?", {"first_name": "Ana"})
    assert rendering.fill_note(body, None) == "Hi Ana. Chat?"
    assert (
        rendering.fill_note(body, "Your Java work stood out.")
        == "Hi Ana. Your Java work stood out. Chat?"
    )


def test_first_text_names_the_agency_and_says_how_to_stop():
    first = rendering.sms_body("Hi Ana", "Acme", first_in_thread=True)
    assert first == "Acme: Hi Ana\nReply STOP to opt out."
    assert rendering.sms_body("Hi Ana", "Acme", first_in_thread=False) == "Hi Ana"
    assert (
        rendering.sms_body("Acme here. Text STOP to end.", "Acme", first_in_thread=True).count(
            "STOP"
        )
        == 1
    )


def test_values():
    assert rendering.first_name("maria josé garcia") == "Maria"
    assert rendering.first_name(None) == "there"
    assert rendering.rate_text(Decimal("60"), Decimal("70"), "hour") == "$60–$70/hr"
    assert rendering.rate_text(None, Decimal("120000"), "year") == "$120,000/yr"
    assert rendering.location_text("Dallas", "TX", "hybrid") == "Dallas, TX (hybrid)"
    assert rendering.location_text("Dallas", "TX", "remote") == "Remote"


@pytest.mark.parametrize(
    ("body", "word"),
    [
        ("STOP", "stop"), ("Stop.", "stop"), ("unsubscribe", "stop"), ("Opt out", "stop"),
        ("STOP ALL", "stop"), ("quit", "stop"), ("START", "start"), ("unstop", "start"),
        ("HELP", "help"), ("stop by tomorrow?", None), ("Yes", None), ("", None),
    ],
)  # fmt: skip
def test_keywords(body, word):
    assert compliance.keyword(body) == word


def test_quiet_hours():
    noon_ct = datetime(2026, 9, 29, 17, 0, tzinfo=UTC)
    assert compliance.next_allowed(noon_ct, compliance.zones_for("TX"), 8, 20) is None
    night = datetime(2026, 9, 29, 3, 7, tzinfo=UTC)  # 11:07 pm Eastern
    assert compliance.next_allowed(night, compliance.zones_for("NY"), 8, 20) == datetime(
        2026, 9, 29, 12, 0, tzinfo=UTC
    )
    # Unknown state: 8 am Pacific is the first time inside the window in every zone.
    assert compliance.next_allowed(night, compliance.zones_for(None), 8, 20) == datetime(
        2026, 9, 29, 15, 0, tzinfo=UTC
    )
    late = datetime(2026, 9, 30, 0, 30, tzinfo=UTC)  # 8:30 pm Eastern, 5:30 pm Pacific
    assert compliance.next_allowed(late, compliance.zones_for(None), 8, 20) is not None


def test_the_rules_sort_most_of_the_labelled_replies():
    cases = [
        json.loads(line)
        for line in REPLIES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(cases) >= 60
    correct = sum(by_rules(case["reply"]).label.value == case["label"] for case in cases)
    # The rules are the fallback when the AI is off; scripts/eval_reply_classification.py
    # measures the AI on the same set.
    assert correct / len(cases) >= 0.7, correct


def _note_input(found: bool = True) -> NoteInput:
    coverage = [SkillEvidence(skill="Kafka", kind="must", found=found, evidence=None)]
    rule = RuleScore(50, coverage, "", [], [], 1, 0.0)
    profile = (
        '<candidate key="c01">\nTotal experience: 6 years\nSkills: Java, Spring Boot\n'
        "Roles: Backend developer, 16 months\n</candidate>"
    )
    return NoteInput("<job>Title: Java</job>", profile, rule)


@pytest.mark.parametrize(
    ("note", "evidence", "ok"),
    [
        (
            "Your 6 years of Spring Boot work stood out.",
            ["Spring Boot", "Total experience: 6 years"],
            True,
        ),
        ("Your 9 years of Java stood out.", ["Java"], False),  # the number isn't in the profile
        ("Your Go work stood out.", ["Go"], False),  # the evidence isn't in the profile
        ("Your Java work stood out.", [], False),  # no evidence
        ("We can pay $80/hr for your Java work.", ["Java"], False),  # pay talk
        ("Your Kafka work stood out.", ["Java"], False),  # a must-have the resume doesn't show
        # Named things the profile doesn't have, with honest-looking evidence.
        (
            "Your Kubernetes leadership at Google and your AWS architecture work stood out.",
            ["Java"],
            False,
        ),
        ("Your kubernetes work stood out.", ["Java"], False),  # a known skill, lowercase
        ("Your 1 year of Java stood out.", ["Java"], False),  # "1" is only part of other numbers
        ("Google noticed your Java work.", ["Java"], False),  # an invented first word
        ("With 6 years of Java, you stood out.", ["Java"], True),  # an ordinary opener
        ("Your Java and Spring Boot work stood out.", ["Java", "Spring Boot"], True),
    ],
)
def test_personal_notes_must_be_grounded(note, evidence, ok):
    output = PersonalNoteOutput(note=note, evidence=evidence)
    assert (grounded(output, _note_input(found=False), Channel.SMS) is not None) is ok


def test_the_opt_out_line_is_kept_unless_the_text_already_has_one():
    office = rendering.sms_body(
        "Acme: Feel free to stop by our office.", "Acme", first_in_thread=True
    )
    assert office.endswith(rendering.OPT_OUT_LINE)
    own = rendering.sms_body("Acme: Hi! Text STOP to opt out.", "Acme", first_in_thread=True)
    assert rendering.OPT_OUT_LINE not in own


def test_the_rules_dont_read_ordinary_negatives_as_a_wrong_number():
    assert by_rules("this is not urgent but call me").label.value != "wrong_number"
    assert by_rules("Sorry, this isn't him").label.value == "wrong_number"
    assert by_rules("you have the wrong guy").label.value == "wrong_number"


def test_hawaii_and_alaska_numbers_without_a_state_use_their_own_zone():
    assert compliance.zones_for(None, "+18085550100") == ("Pacific/Honolulu",)
    assert compliance.zones_for("", "+19075550100") == ("America/Anchorage",)
    assert compliance.zones_for(None, "+15125550100") == compliance.CONTINENTAL
    assert compliance.zones_for(None, "+16715550100") == ("Pacific/Guam",)
    assert compliance.zones_for(None, "+17875550100") == ("America/Puerto_Rico",)
    assert compliance.zones_for("TX", "+18085550100") == compliance.STATE_ZONES["TX"]  # state wins
    # 17:00 UTC is 7 am in Honolulu: too early for a text there.
    noon_utc = datetime(2026, 10, 5, 17, 0, tzinfo=UTC)
    assert compliance.next_allowed(noon_utc, ("Pacific/Honolulu",), 8, 20) is not None


def test_the_rules_read_an_opt_out_in_other_words():
    for reply in (
        "please stop",
        "Stop it",
        "no more texts",
        "Leave me alone.",
        "stop sending me these messages every day",
        "I want to opt out",
    ):
        assert by_rules(reply).label.value == "opt_out", reply
    # A stop word inside a longer, ordinary sentence is not an opt-out.
    assert by_rules("Can I stop by your office on Tuesday to talk about the role?").label.value != (
        "opt_out"
    )
