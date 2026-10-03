"""The bench hard filters: visa, tax terms, rate, location and freshness (pure functions)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from app.modules.candidates.models import RateUnit, WorkAuthorization
from app.modules.jobs.models import JobStatus, RemoteType
from app.modules.matching import fit
from app.modules.matching.terms import ConsultantTerms, RequirementTerms

NOW = datetime(2026, 9, 29, 12, tzinfo=UTC)


def consultant(**overrides: Any) -> ConsultantTerms:
    values: dict[str, Any] = {
        "visa": WorkAuthorization.H1B,
        "tax_terms": frozenset({"c2c"}),
        "rate_floor": Decimal(60),
        "rate_unit": RateUnit.HOUR,
        "remote_only": False,
        "relocation_ok": None,
        "preferred_locations": (),
        "city": "Dallas",
        "state": "TX",
        "country": "US",
    }
    return ConsultantTerms(**(values | overrides))


def job(**overrides: Any) -> RequirementTerms:
    values: dict[str, Any] = {
        "kind": "external_requirement",
        "status": JobStatus.ACTIVE,
        "visa_allowed": frozenset(),
        "visa_blocked": frozenset(),
        "tax_terms": frozenset({"c2c"}),
        "c2c_allowed": True,
        "third_party_ok": None,
        "pay_ceiling": Decimal(70),
        "bill_rate": None,
        "rate_unit": RateUnit.HOUR,
        "remote_type": RemoteType.HYBRID,
        "city": "Dallas",
        "state": "TX",
        "country": "US",
        "expires_at": None,
    }
    return RequirementTerms(**(values | overrides))


def test_a_consultant_who_fits_every_term_passes():
    result = fit.evaluate(consultant(), job(visa_allowed=frozenset({"h1b", "gc_ead"})), now=NOW)
    assert result.eligible and result.blocked_by is None and result.flags == []
    assert [check.name for check in result.checks] == list(fit.CHECKS)
    assert result.check("visa").reason == "H-1B accepted"
    assert result.check("tax_terms").reason == "C2C works for both"
    assert result.check("rate").reason == "$60/hr minimum fits the job's $70/hr"
    assert result.check("location").reason == "Based in Dallas, TX"


# --- visa (rule 17) ---


@pytest.mark.parametrize(
    ("allowed", "blocked", "reason"),
    [
        ({"us_citizen", "green_card"}, set(), "Accepts Green card/US citizen only; consultant is H-1B"),  # noqa: E501
        (set(), {"h1b"}, "H-1B is excluded (no H-1B)"),
        ({"h1b", "gc_ead"}, {"h1b"}, "H-1B is excluded (no H-1B)"),
    ],
)  # fmt: skip
def test_a_blocked_or_unlisted_visa_is_blocked(allowed, blocked, reason):
    result = fit.evaluate(
        consultant(), job(visa_allowed=frozenset(allowed), visa_blocked=frozenset(blocked)), now=NOW
    )
    assert result.blocked_by == "visa"
    assert result.check("visa").reason == reason


def test_an_allowed_visa_passes_and_no_restriction_passes_anyone():
    listed = job(visa_allowed=frozenset({"h1b", "gc_ead"}), visa_blocked=frozenset({"opt_ead"}))
    assert fit.visa(consultant(), listed).passed is True
    assert fit.visa(consultant(visa=WorkAuthorization.OTHER), job()).passed is True


def test_an_unknown_visa_passes_flagged_only_when_the_job_restricts_it():
    restricted = fit.visa(consultant(visa=None), job(visa_blocked=frozenset({"h1b"})))
    assert (restricted.passed, restricted.flag) == (None, "work_authorization_unknown")
    open_to_all = fit.visa(consultant(visa=None), job())
    assert (open_to_all.passed, open_to_all.flag) == (True, None)


# --- tax terms (rule 17) ---


@pytest.mark.parametrize(
    ("mine", "listed", "c2c_allowed", "reason"),
    [
        ({"c2c"}, {"w2"}, None, "W2 only; consultant takes C2C"),
        ({"c2c"}, set(), False, "No C2C; consultant takes C2C only"),
        ({"c2c", "1099"}, {"w2"}, False, "W2 only; consultant takes 1099/C2C"),
    ],
)  # fmt: skip
def test_tax_terms_the_job_rules_out_block(mine, listed, c2c_allowed, reason):
    result = fit.evaluate(
        consultant(tax_terms=frozenset(mine)),
        job(tax_terms=frozenset(listed), c2c_allowed=c2c_allowed),
        now=NOW,
    )
    assert result.blocked_by == "tax_terms"
    assert result.check("tax_terms").reason == reason


def test_one_shared_tax_term_is_enough():
    check = fit.tax_terms(
        consultant(tax_terms=frozenset({"c2c", "w2"})),
        job(tax_terms=frozenset(), c2c_allowed=False),
    )
    assert (check.passed, check.reason) == (True, "W2 works for both")
    both = fit.tax_terms(
        consultant(tax_terms=frozenset({"w2"})), job(tax_terms=frozenset({"c2c", "w2"}))
    )
    assert both.passed is True


def test_unknown_tax_terms_pass():
    unstated = fit.tax_terms(consultant(), job(tax_terms=frozenset(), c2c_allowed=None))
    assert (unstated.passed, unstated.flag, unstated.reason) == (None, None, "Tax terms not stated")
    # "C2C allowed" alone doesn't say W2 is refused.
    w2 = fit.tax_terms(
        consultant(tax_terms=frozenset({"w2"})), job(tax_terms=frozenset(), c2c_allowed=True)
    )
    assert w2.passed is None
    missing = fit.tax_terms(consultant(tax_terms=frozenset()), job())
    assert (missing.passed, missing.flag) == (None, "tax_terms_unknown")


# --- rate ---


def test_a_minimum_above_the_ceiling_plus_leeway_is_blocked():
    check = fit.rate(consultant(rate_floor=Decimal(78)), job())
    assert check.passed is False
    assert check.reason == "$78/hr minimum is above the job's $70/hr"


def test_a_minimum_within_the_leeway_passes_flagged():
    check = fit.rate(consultant(rate_floor=Decimal(76)), job())
    assert (check.passed, check.flag) == (True, "rate_above_max")


def test_without_a_ceiling_the_bill_rate_is_the_limit_with_no_leeway():
    assert (
        fit.rate(
            consultant(rate_floor=Decimal(81)), job(pay_ceiling=None, bill_rate=Decimal(80))
        ).passed
        is False
    )
    assert (
        fit.rate(
            consultant(rate_floor=Decimal(80)), job(pay_ceiling=None, bill_rate=Decimal(80))
        ).passed
        is True
    )


def test_rates_compare_in_the_jobs_unit():
    yearly = consultant(rate_floor=Decimal(166_400), rate_unit=RateUnit.YEAR)  # $80/hr
    assert fit.rate(yearly, job()).passed is False
    salaried = job(pay_ceiling=Decimal(150_000), rate_unit=RateUnit.YEAR)
    assert fit.rate(consultant(rate_floor=Decimal(60)), salaried).passed is True  # $124,800


def test_unknown_rates_pass():
    assert fit.rate(consultant(rate_floor=None, rate_unit=None), job()).passed is None
    assert fit.rate(consultant(), job(pay_ceiling=None, rate_unit=None)).passed is None


# --- location ---


def test_remote_only_consultants_never_see_onsite_or_hybrid_jobs():
    for arrangement in (RemoteType.ONSITE, RemoteType.HYBRID):
        result = fit.evaluate(consultant(remote_only=True), job(remote_type=arrangement), now=NOW)
        assert result.blocked_by == "location"
    assert fit.location(consultant(remote_only=True), job(remote_type=RemoteType.REMOTE)).passed
    unknown = fit.location(consultant(remote_only=True), job(remote_type=None))
    assert (unknown.passed, unknown.flag) == (None, "remote_unknown")


def test_an_onsite_job_in_another_state_needs_a_preference_or_relocation():
    nj = job(city="Jersey City", state="NJ", remote_type=RemoteType.ONSITE)
    blocked = fit.location(consultant(), nj)
    assert blocked.passed is False
    assert blocked.reason == (
        "Based in Dallas, TX; the job is onsite in Jersey City, NJ (relocation not on file)"
    )
    assert "not open to relocating" in fit.location(consultant(relocation_ok=False), nj).reason
    moving = fit.location(consultant(relocation_ok=True), nj)
    assert (moving.passed, moving.flag) == (True, "relocation")
    for preference in ("NJ", "New Jersey", "Jersey City, NJ", "Anywhere in US"):
        check = fit.location(consultant(preferred_locations=(preference,)), nj)
        assert (check.passed, check.reason) == (True, f"Prefers {preference}"), preference
    other_city = fit.location(consultant(preferred_locations=("Newark, NJ",)), nj)
    assert other_city.passed is False


def test_remote_jobs_fit_anyone_in_the_same_country():
    remote = job(remote_type=RemoteType.REMOTE, city=None, state=None)
    assert fit.location(consultant(state="WA", city="Seattle"), remote).passed is True
    assert fit.location(consultant(country="CA"), remote).passed is False


def test_unknown_locations_pass():
    nowhere = fit.location(consultant(city=None, state=None), job(state="NJ", city="Newark"))
    assert (nowhere.passed, nowhere.flag) == (None, "location_unknown")
    unstated = fit.location(consultant(), job(city=None, state=None))
    assert unstated.passed is None and unstated.flag is None


# --- open ---


def test_expired_or_closed_jobs_are_blocked():
    expired = fit.evaluate(consultant(), job(expires_at=NOW - timedelta(minutes=1)), now=NOW)
    assert expired.blocked_by == "open"
    assert expired.check("open").reason == "Expired Sep 29"
    assert fit.open_now(job(status=JobStatus.FILLED), NOW).reason == "The job is filled"
    assert fit.open_now(job(status=JobStatus.ON_HOLD), NOW).passed is True
    assert fit.open_now(job(expires_at=NOW + timedelta(days=1)), NOW).passed is True


def test_the_first_failing_check_is_the_reason():
    result = fit.evaluate(
        consultant(rate_floor=Decimal(90)),
        job(visa_blocked=frozenset({"h1b"}), remote_type=RemoteType.ONSITE, state="NJ"),
        now=NOW,
    )
    assert result.blocked_by == "visa"
    assert [c.name for c in result.checks if c.passed is False] == ["visa", "rate", "location"]
