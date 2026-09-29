"""The job-board adapters: the searches they send and the postings they make of the results."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.modules.sources import adapters
from app.modules.sources.adapters.base import SourceConfigError
from app.modules.sources.adapters.boards import window_days
from app.modules.sources.adapters.dice import DiceAdapter, DiceConfig
from app.modules.sources.adapters.indeed import IndeedAdapter
from app.modules.sources.adapters.linkedin import LinkedInAdapter
from app.modules.sources.adapters.theirstack import TheirStackConfig
from app.modules.sources.models import AdapterKind, Provider
from tests.modules.sources.helpers import FakeApify, FakeTheirStack, dice_item

NOW = datetime(2026, 9, 29, 12, 0, tzinfo=UTC)


def _dice(fake: FakeApify, **config) -> DiceAdapter:
    settings = DiceConfig(**({"keywords": ["Java Developer"]} | config))
    return DiceAdapter(settings, "token", {}, client=lambda token, **_: fake, now=lambda: NOW)


def test_dice_searches_third_party_roles_by_default():
    fake = FakeApify(items={"Java Developer": [dice_item("abc-1", "Java Developer")]})
    result = _dice(fake, keywords=["Java Developer", "Python Developer"]).fetch(None)
    first = fake.calls[0]
    assert first["actor"] == "sian.agency~dice-jobs-scraper"
    assert first["input"] | {"query": None} == {
        "searchMode": "byQuery",
        "scrapeMode": "detail",
        "query": None,
        "location": "United States",
        "sort": "date",
        "postedDate": "ONE",
        "employmentType": "THIRD_PARTY",
        "isRemote": False,
        "maxResults": 25,
    }
    assert [call["input"]["query"] for call in fake.calls] == ["Java Developer", "Python Developer"]
    assert result.details["searches"] == [
        {"keywords": "Java Developer", "results": 1},
        {"keywords": "Python Developer", "results": 0},
    ]


def test_a_dice_item_becomes_a_posting():
    fake = FakeApify(items={"Java Developer": [dice_item("abc-1", "Java Developer")]})
    [posting] = _dice(fake).fetch(None).postings
    assert posting.external_id == "abc-1"
    assert posting.url == "https://www.dice.com/job-detail/abc-1"
    assert posting.title == "Java Developer" and posting.company == "Prime Vendor Inc"
    assert posting.location_text == "Dallas, TX"
    assert posting.posted_at == datetime(2026, 9, 29, 10, 0, tzinfo=UTC)
    assert "Java 17" in posting.body and "<li>" not in posting.body
    assert posting.raw["employment_type"] == "THIRD_PARTY"
    assert posting.raw["salary_raw"] == "$60 - $65/hr"


def test_dice_items_without_a_title_or_id_are_skipped():
    items = [dice_item("", "No id", url=None), dice_item("x-2", ""), dice_item("x-3", "Kept")]
    fake = FakeApify(items={"Java Developer": items})
    result = _dice(fake).fetch(None)
    assert [p.title for p in result.postings] == ["Kept"]
    assert result.skipped == 2


def test_only_web_links_are_kept_as_posting_urls():
    item = dice_item("x-9", "Java Developer", url="javascript:alert(1)")
    [posting] = _dice(FakeApify(items={"Java Developer": [item]})).fetch(None).postings
    assert posting.url is None and posting.external_id == "x-9"


def test_missed_runs_widen_the_posted_date_window():
    config = DiceConfig(keywords=["Java"], posted_within_days=1)
    assert window_days(config, None, NOW) == 1
    assert window_days(config, NOW - timedelta(hours=3), NOW) == 1
    assert window_days(config, NOW - timedelta(days=2, hours=1), NOW) == 3
    assert window_days(config, NOW - timedelta(days=40), NOW) == 14
    fake = FakeApify()
    _dice(fake).fetch(NOW - timedelta(days=5))
    assert fake.calls[0]["input"]["postedDate"] == "SEVEN"


def test_dice_settings_are_checked():
    with pytest.raises(ValidationError):
        DiceConfig(keywords=[])
    with pytest.raises(ValidationError):
        DiceConfig(keywords=["Java"] * 11)
    with pytest.raises(ValidationError):
        DiceConfig(keywords=["Java"], actor_id="not an actor")
    assert DiceConfig(keywords=["Java"], actor_id="me/dice").actor_id == "me~dice"


@pytest.mark.parametrize(
    "adapter_class,domain", [(IndeedAdapter, "indeed.com"), (LinkedInAdapter, "linkedin.com")]
)
def test_theirstack_boards_search_their_own_domain_for_c2c_roles(adapter_class, domain):
    fake = FakeTheirStack(
        items=[
            {
                "id": 991,
                "job_title": "Data Engineer",
                "url": f"https://www.{domain}/jobs/view/991",
                "source_url": f"https://www.{domain}/jobs/view/991",
                "date_posted": "2026-09-28",
                "company_object": {"name": "Acme Bank"},
                "long_location": "Charlotte, NC 28202",
                "description": "Data Engineer, C2C. Snowflake and dbt.",
                "salary_string": "$70/hr",
            }
        ]
    )
    settings = TheirStackConfig(keywords=["Data Engineer"])
    adapter = adapter_class(settings, "key", {}, client=lambda key, **_: fake, now=lambda: NOW)
    [posting] = adapter.fetch(None).postings
    filters = fake.calls[0]["filters"]
    assert filters["url_domain_or"] == [domain]
    assert filters["job_title_or"] == ["Data Engineer"]
    assert filters["job_country_code_or"] == ["US"]
    assert filters["posted_at_max_age_days"] == 1
    assert any("c2c" in pattern for pattern in filters["job_description_pattern_or"])
    assert posting.external_id == "991" and posting.company == "Acme Bank"
    assert posting.posted_at == datetime(2026, 9, 28, tzinfo=UTC)
    assert posting.url == f"https://www.{domain}/jobs/view/991"


def test_theirstack_c2c_filter_can_be_turned_off():
    fake = FakeTheirStack()
    settings = TheirStackConfig(keywords=["QA"], c2c_only=False)
    IndeedAdapter(settings, "key", {}, client=lambda key, **_: fake).fetch(None)
    assert "job_description_pattern_or" not in fake.calls[0]["filters"]


def test_board_sources_need_their_api_key():
    with pytest.raises(SourceConfigError, match="Apify API key"):
        DiceAdapter(DiceConfig(keywords=["Java"]), None, {}, client=lambda *_: FakeApify()).fetch(
            None
        )


def test_health_checks_try_once_and_say_what_they_found():
    fake = FakeApify()
    options: list[dict] = []

    def client(token, **given):
        options.append(given)
        return fake

    adapter = DiceAdapter(DiceConfig(keywords=["Java"]), "token", {}, client=client)
    assert adapter.health_check() == (
        "Connected to Apify as bench-team. Actor found: Dice Jobs Scraper."
    )
    assert options == [{"attempts": 1, "timeout": 15.0}]


def test_the_registry_pairs_each_board_with_its_provider():
    assert adapters.adapter_class(AdapterKind.DICE, Provider.APIFY) is DiceAdapter
    assert adapters.adapter_class(AdapterKind.LINKEDIN, Provider.THEIRSTACK) is LinkedInAdapter
    with pytest.raises(SourceConfigError, match="can't use"):
        adapters.adapter_class(AdapterKind.LINKEDIN, Provider.APIFY)
