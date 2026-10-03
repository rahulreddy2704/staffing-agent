"""Done-when: knockout rules work on test cases. Reading answers, knockouts, the score and the
summary, by rules only (no database, no AI)."""

import pytest

from app.modules.prescreen import answers, results
from app.modules.prescreen.agency_settings import PrescreenSettings
from app.modules.prescreen.results import Pay

QUESTIONS = [
    {"key": "interest", "kind": "interest", "text": "?", "skill": None, "options": []},
    {"key": "availability", "kind": "availability", "text": "?", "skill": None, "options": []},
    {"key": "rate", "kind": "rate", "text": "?", "skill": None, "options": []},
    {"key": "work_auth", "kind": "work_auth", "text": "?", "skill": None, "options": []},
    {"key": "sponsorship", "kind": "sponsorship", "text": "?", "skill": None, "options": []},
    {"key": "skill_1", "kind": "skill", "text": "?", "skill": "Java", "options": []},
    {"key": "rtr", "kind": "rtr", "text": "?", "skill": None, "options": []},
]
HOURLY = Pay(70.0, "hour")


def _settled(**values) -> dict:
    return {key: {"text": "x", "value": value, "follow_ups": 0} for key, value in values.items()}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Yes", True),
        ("yep, still keen", True),
        ("No", False),
        ("Nope", False),
        ("I'm not interested anymore", False),
        ("Not a problem", True),
        ("I'd rather not relocate", False),
        ("Not sure yet", None),
        ("maybe", None),
        ("purple", None),
    ],
)
def test_yes_no(text, expected):
    assert answers.yes_no(text) is expected


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        ("work_auth", "I'm a US citizen", True),
        ("work_auth", "I'm not a citizen, but I have a green card", True),
        ("work_auth", "I'm not authorized to work here", False),
        ("work_auth", "no", False),
        ("sponsorship", "No, I'm a citizen", False),
        ("sponsorship", "I don't need sponsorship", False),
        ("sponsorship", "I'm on H1B, so a transfer", True),
        ("interest", "Still interested!", True),
        ("location", "Happy to relocate", True),
        ("location", "Remote only for me", False),
    ],
)
def test_yes_no_by_kind(kind, text, expected):
    reading = answers.read({"key": kind, "kind": kind, "text": "?"}, text, can_follow_up=True)
    assert reading.value is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("65/hr", {"amount": 65.0, "unit": "hour"}),
        ("$60-70 an hour", {"amount": 60.0, "unit": "hour"}),
        ("120k", {"amount": 120_000.0, "unit": "year"}),
        ("$135,000 per year", {"amount": 135_000.0, "unit": "year"}),
        ("negotiable", None),
    ],
)
def test_rate(text, expected):
    assert answers.rate(text) == expected


@pytest.mark.parametrize(
    ("text", "weeks"),
    [("Right away", 0), ("2 weeks notice", 2), ("a month", 4.3), ("30 days", 4.3), ("hmm", None)],
)
def test_notice(text, weeks):
    assert answers.notice_weeks(text) == weeks


def test_unreadable_answers_get_one_follow_up_and_never_mention_pay():
    rate_q = {"key": "rate", "kind": "rate", "text": "?"}
    first = answers.read(rate_q, "depends, what does it pay?", can_follow_up=True)
    assert first.vague and first.value is None
    assert first.follow_up.startswith("Your recruiter will answer your questions")
    assert not answers.read(rate_q, "still depends", can_follow_up=False).vague
    skill = {"key": "skill_1", "kind": "skill", "text": "?", "skill": "Java"}
    thin = answers.read(skill, "yes I know it", can_follow_up=True)
    assert thin.vague and thin.rating == 1 and "Java" in thin.follow_up
    deep = answers.read(
        skill, "6 years of Java building payment APIs with Spring Boot", can_follow_up=True
    )
    assert deep.rating == 3 and not deep.vague
    assert answers.read(skill, "No experience with it", can_follow_up=True).rating == 0


def test_rate_far_above_the_max_knocks_out():
    settings = PrescreenSettings(rate_tolerance_pct=15)
    # 80 is within 15% of 70 (80.5): a red flag, not a knockout.
    near = _settled(rate={"amount": 80.0, "unit": "hour"})
    assert results.knockouts(near, HOURLY, settings) == []
    assert "Wants $80/hr, above the job's max of $70/hr." in results.red_flags(
        QUESTIONS, near, HOURLY, []
    )
    far = _settled(rate={"amount": 95.0, "unit": "hour"})
    assert results.knockouts(far, HOURLY, settings) == ["rate_above_max"]
    # A salary is compared per hour: 200k a year is about $96/hr.
    salary = _settled(rate={"amount": 200_000.0, "unit": "year"})
    assert results.knockouts(salary, HOURLY, settings) == ["rate_above_max"]
    # No max on the job: nothing to compare.
    assert results.knockouts(far, Pay(None, "hour"), settings) == []
    # A tolerance of 50% lets 95 through.
    assert results.knockouts(far, HOURLY, PrescreenSettings(rate_tolerance_pct=50)) == []


def test_no_work_authorization_knocks_out_and_sponsorship_only_when_set():
    settings = PrescreenSettings()
    assert results.knockouts(_settled(work_auth=False), HOURLY, settings) == [
        "no_work_authorization"
    ]
    assert results.knockouts(_settled(work_auth=None), HOURLY, settings) == []
    sponsor = _settled(work_auth=True, sponsorship=True)
    assert results.knockouts(sponsor, HOURLY, settings) == []
    strict = PrescreenSettings(knockout_sponsorship=True)
    assert results.knockouts(sponsor, HOURLY, strict) == ["needs_sponsorship"]
    off = PrescreenSettings(knockout_no_work_auth=False)
    assert results.knockouts(_settled(work_auth=False), HOURLY, off) == []
    # A pending answer (waiting on a follow-up) never knocks out.
    pending = {"work_auth": {"text": "eh", "pending": True}}
    assert results.knockouts(pending, HOURLY, settings) == []


def test_a_strong_screen_scores_high_with_a_five_line_summary():
    done = _settled(
        interest=True,
        availability=2.0,
        rate={"amount": 65.0, "unit": "hour"},
        work_auth=True,
        sponsorship=False,
        rtr=True,
    )
    done["skill_1"] = {"text": "x", "value": None, "rating": 3, "follow_ups": 0}
    fit = results.score(QUESTIONS, done, HOURLY, 15)
    assert fit == 100
    flags = results.red_flags(QUESTIONS, done, HOURLY, [])
    assert flags == []
    lines = results.summary(QUESTIONS, done, HOURLY, fit=fit, flags=flags, reasons=[])
    assert lines == [
        "Interested; can start in about 2 weeks.",
        "Rate: wants $65/hr; the job pays up to $70/hr.",
        "Authorized to work in the US; no sponsorship needed.",
        "Skills: solid on Java.",
        "Fit 100/100, 0 red flags; agreed to be represented.",
    ]


def test_a_knocked_out_screen_scores_low_and_says_why():
    partial = _settled(interest=True, availability=0.0, rate={"amount": 120.0, "unit": "hour"})
    reasons = results.knockouts(partial, HOURLY, PrescreenSettings())
    fit = results.score(QUESTIONS, partial, HOURLY, 15)
    flags = results.red_flags(QUESTIONS, partial, HOURLY, reasons)
    lines = results.summary(QUESTIONS, partial, HOURLY, fit=fit, flags=flags, reasons=reasons)
    assert fit == 30  # interest, a start date, and no location to ask about
    assert flags == ["Wants $120/hr, well above the job's max of $70/hr."]
    assert lines[3] == "Skills: not reached."
    assert lines[4] == "Closed early: rate well above the job's max. Fit 30/100, 1 red flag."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Audit M2: a trailing k covers the whole range; the amount next to the pay unit wins
        # over durations and other numbers; a month is converted; ambiguity reads as unclear.
        ("50-60k", {"amount": 50_000.0, "unit": "year"}),
        ("65 an hour, 5 years experience", {"amount": 65.0, "unit": "hour"}),
        ("2 weeks notice, 80/hr", {"amount": 80.0, "unit": "hour"}),
        ("8000 a month", {"amount": 96_000.0, "unit": "year"}),
        ("65 hourly", {"amount": 65.0, "unit": "hour"}),
        ("60 or 70", None),
        ("around 700", None),
    ],
)
def test_rate_reads_the_amount_next_to_the_pay_unit(text, expected):
    assert answers.rate(text) == expected


@pytest.mark.parametrize(
    ("kind", "text", "expected"),
    [
        # Audit M3: only a clear reading of these answers can knock out.
        ("sponsorship", "I can work without sponsorship", False),
        ("sponsorship", "I am authorized to work in the US", None),
        ("sponsorship", "I won't need any sponsorship", False),
        ("sponsorship", "I will need sponsorship", True),
        ("work_auth", "I will need sponsorship", None),
        ("work_auth", "No, I am a citizen", None),
        ("work_auth", "I am authorized to work in the US", True),
        ("work_auth", "I'm not a citizen", None),
        ("work_auth", "No idea really, I would have to check with my lawyer first", None),
        ("work_auth", "I can't say", None),
    ],
)
def test_knockout_answers_are_read_strictly(kind, text, expected):
    reading = answers.read({"key": kind, "kind": kind, "text": "?"}, text, can_follow_up=False)
    assert reading.value is expected
    settings = PrescreenSettings(knockout_sponsorship=True)
    if expected is None:  # unclear never knocks out
        assert results.knockouts(_settled(**{kind: reading.value}), HOURLY, settings) == []


def test_a_declined_candidate_scores_nothing():
    # Audit L2: no points for location or skills that were never asked.
    declined = _settled(interest=False)
    assert results.score(QUESTIONS, declined, HOURLY, 15) == 0
    no_skills = [q for q in QUESTIONS if q["kind"] != "skill"]
    assert results.score(no_skills, declined, HOURLY, 15) == 0


def test_solid_skill_answers_must_name_the_skill():
    # Audit L3: filler words can't earn "solid".
    skill = {"key": "skill_1", "kind": "skill", "text": "?", "skill": "Kubernetes"}
    filler = "Lots of years, very experienced, built many big systems at scale for 10 years"
    assert answers.read(skill, filler, can_follow_up=False).rating == 2
    named = "10 years running Kubernetes clusters for big systems at scale"
    assert answers.read(skill, named, can_follow_up=False).rating == 3
    assert answers.capped(3, "Spring Boot", "Built springboot services for 5 years") == 3
