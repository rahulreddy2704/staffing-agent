"""BS8 gate rules, pure: each step, its reason code, and the order the steps run in."""

from datetime import UTC, datetime, timedelta

from app.modules.candidates.models import WorkAuthorization
from app.modules.matching.terms import ConsultantTerms
from app.modules.requirements import gate_rules as rules

NOW = datetime(2026, 11, 5, 12, 0, tzinfo=UTC)


def skills(*names: str) -> frozenset[str]:
    return rules.skill_keys(names)


def view(**overrides) -> rules.PostingView:
    base = dict(
        fingerprint="fp-a",
        seen_at=NOW - timedelta(hours=2),
        location_text="Charlotte, NC",
        end_client="Harrowgate",
        skills=skills("Java", "Kafka"),
        c2c_allowed=True,
        third_party_ok=None,
        work_auth_allowed=frozenset(),
        work_auth_blocked=frozenset(),
        tax_terms=frozenset(),
        city="Charlotte",
        state="NC",
        vendor_company=None,
        vendor_domain=None,
        contact_email=None,
        contact_name=None,
    )
    base.update(overrides)
    return rules.PostingView(**base)


def consultant(*names: str, visa: WorkAuthorization | None = None) -> rules.BenchConsultant:
    terms = ConsultantTerms(
        visa=visa,
        tax_terms=frozenset(),
        rate_floor=None,
        rate_unit=None,
        remote_only=False,
        relocation_ok=None,
        preferred_locations=(),
        city=None,
        state=None,
        country=None,
    )
    return rules.BenchConsultant(terms=terms, skills=skills(*names))


def decide(posting: rules.PostingView, bench=None, known=None, *, pct=50, hours=72) -> str | None:
    return rules.decide(
        posting,
        now=NOW,
        max_age_hours=hours,
        overlap_pct=pct,
        consultants=[consultant("Java", "Kafka", "Docker")] if bench is None else bench,
        known_fingerprints=known or {},
    )


def test_a_fresh_posting_with_a_fitting_consultant_passes():
    assert decide(view()) is None


def test_stale_is_judged_on_the_posting_date_within_max_age():
    assert decide(view(seen_at=NOW - timedelta(hours=73))) == rules.REASON_STALE
    assert decide(view(seen_at=NOW - timedelta(hours=71))) is None
    assert decide(view(seen_at=NOW - timedelta(hours=73)), hours=96) is None


def test_a_non_us_location_is_dropped():
    assert decide(view(location_text="Bangalore, India")) == rules.REASON_NOT_US
    assert decide(view(location_text="Remote (US)")) is None


def test_w2_only_and_no_third_party_are_dropped_before_the_bench_is_read():
    assert decide(view(c2c_allowed=False)) == rules.REASON_W2_ONLY
    assert decide(view(third_party_ok=False)) == rules.REASON_NO_THIRD_PARTY
    # Unknown C2C is not a reason to drop: the bench's own tax terms decide later.
    assert decide(view(c2c_allowed=None)) is None


def test_a_known_fingerprint_makes_a_duplicate():
    assert decide(view(fingerprint="fp-a"), known={"fp-a": None}) == rules.REASON_DUPLICATE
    assert decide(view(fingerprint="fp-b"), known={"fp-a": None}) is None


def test_no_consultants_on_the_bench_is_an_empty_bench():
    assert decide(view(), bench=[]) == rules.REASON_EMPTY_BENCH


def test_a_consultant_without_the_skills_is_no_bench_fit():
    assert decide(view(), bench=[consultant("COBOL")]) == rules.REASON_NO_BENCH_FIT


def test_skill_overlap_is_inclusive_at_the_minimum():
    one_of_two = [consultant("Java")]  # 1 of the posting's 2 skills: 50%
    assert decide(view(), bench=one_of_two, pct=50) is None
    assert decide(view(), bench=one_of_two, pct=51) == rules.REASON_NO_BENCH_FIT


def test_no_extracted_skills_cannot_rule_a_consultant_out():
    assert decide(view(skills=frozenset()), bench=[consultant("COBOL")]) is None


def test_a_visa_the_job_blocks_is_no_bench_fit():
    blocked = view(work_auth_blocked=frozenset({WorkAuthorization.H1B.value}))
    assert decide(blocked, bench=[consultant("Java", "Kafka", visa=WorkAuthorization.H1B)]) == (
        rules.REASON_NO_BENCH_FIT
    )
    assert (
        decide(blocked, bench=[consultant("Java", "Kafka", visa=WorkAuthorization.GREEN_CARD)])
        is None
    )


def test_steps_run_in_order_and_the_first_failure_is_the_reason():
    stale_and_w2 = view(seen_at=NOW - timedelta(days=9), c2c_allowed=False)
    assert decide(stale_and_w2) == rules.REASON_STALE


def test_the_fingerprint_ignores_case_and_punctuation_but_not_the_client():
    same = dict(end_client="Harrowgate", city="Charlotte", state="nc", skill_keys=["java"])
    a = rules.fingerprint(title="Senior Java Developer!", **same)
    b = rules.fingerprint(title="senior  java developer", **same)
    other = rules.fingerprint(title="Senior Java Developer", **{**same, "end_client": "Other"})
    assert a == b
    assert a != other


def test_only_bench_fit_and_empty_bench_keep_their_text():
    assert {rules.REASON_NO_BENCH_FIT, rules.REASON_EMPTY_BENCH} == rules.KEEP_TEXT_REASONS
