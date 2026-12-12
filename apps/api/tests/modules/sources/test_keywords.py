"""Board searches built from the bench: marketed consultants' titles, most common first."""

import uuid

import pytest
from pydantic import ValidationError

from app.core.tenancy import tenant_session
from app.modules.sources.adapters.dice import DiceConfig
from app.modules.sources.keywords import bench_titles, effective_config
from tests.modules.bench.helpers import add_candidate, put_on_bench
from tests.modules.sources.helpers import create_source, dice_source, get_source, run_now
from tests.support import signup


def _bench(client, account, title: str, status: str = "on_bench") -> None:
    candidate_id = add_candidate(account, f"Consultant {uuid.uuid4().hex[:6]}", title=title)
    put_on_bench(client, account, candidate_id, bench_status=status)


def test_bench_titles_are_the_marketed_consultants_most_common_first(client):
    owner = signup(client)
    for title in ["Java Developer", "java developer", "Data Engineer", "Java  Developer"]:
        _bench(client, owner, title)
    _bench(client, owner, "Scrum Master", status="marketing")
    _bench(client, owner, "QA Lead", status="placed")
    _bench(client, owner, "Business Analyst", status="paused")
    add_candidate(owner, "Not On Bench", title="Oracle DBA")
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        assert bench_titles(db) == ["Java Developer", "Data Engineer", "Scrum Master"]
        assert bench_titles(db, limit=1) == ["Java Developer"]


def test_a_source_searches_its_own_list_first_then_the_bench(client):
    owner = signup(client)
    _bench(client, owner, "Data Engineer")
    _bench(client, owner, "Salesforce Developer")
    config = {"keywords": ["Data Engineer", "Kafka Engineer"], "bench_searches": True}
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        searches = effective_config(db, config)["keywords"]
        assert searches == ["Data Engineer", "Kafka Engineer", "Salesforce Developer"]
        assert effective_config(db, {"keywords": ["QA"]}) == {"keywords": ["QA"]}


def test_board_settings_need_a_search_or_the_bench():
    with pytest.raises(ValidationError, match="at least one search"):
        DiceConfig(keywords=[])
    assert DiceConfig(bench_searches=True).keywords == []


def test_a_bench_driven_source_runs_the_bench_titles(client, providers, allowlist):
    owner = signup(client)
    allowlist(owner.agency_id)
    _bench(client, owner, "Java Developer")
    source = create_source(
        client, owner, dice_source(config={"keywords": [], "bench_searches": True})
    )
    run_now(client, owner, source["id"])
    assert [call["input"]["query"] for call in providers.apify.calls] == ["Java Developer"]
    assert get_source(client, owner, source["id"])["last_status"] == "succeeded"


def test_an_empty_bench_with_no_searches_fails_with_a_reason(client, providers):
    owner = signup(client)
    source = create_source(
        client, owner, dice_source(config={"keywords": [], "bench_searches": True})
    )
    run_now(client, owner, source["id"])
    failed = get_source(client, owner, source["id"])
    assert failed["last_status"] == "failed"
    assert "Nothing to search" in failed["last_error"]
    assert providers.apify.calls == []
