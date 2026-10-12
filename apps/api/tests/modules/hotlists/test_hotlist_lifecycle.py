"""A hotlist over time: decisions survive refreshes, closed jobs drop off, the morning run covers
every agency with a bench, and the AI reranks only what changed."""

import re

from app.modules.hotlists import service as hotlists
from app.modules.hotlists.rerank import HotlistRerankOutput
from app.modules.matching.rerank import CandidateAssessment
from tests.fakes import FakeLLM
from tests.modules.hotlists.helpers import hotlist, listed, open_requirement, refresh
from tests.modules.submissions.helpers import bench_consultant, set_job
from tests.support import API, signup

_REQUIREMENT = re.compile(r'<requirement key="(r\d+)">(.*?)</requirement>', re.S)


def _decide(client, account, item_id: str, **body) -> dict:
    response = client.patch(f"{API}/hotlist-items/{item_id}", json=body, headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_decisions_survive_a_refresh_and_closed_jobs_drop_off(client, admin_engine):
    owner = signup(client)
    keep = open_requirement(client, owner, admin_engine)
    turned_down = open_requirement(client, owner, admin_engine, title="Java Lead")
    closing = open_requirement(client, owner, admin_engine, title="Java Engineer")
    consultant = bench_consultant(owner)
    items = {item["job"]["id"]: item["id"] for item in refresh(client, owner, consultant)["items"]}
    assert set(items) == {keep, turned_down, closing}

    _decide(client, owner, items[keep], status="shortlisted")
    _decide(client, owner, items[turned_down], status="rejected", rejection_reason="missing_skills")
    set_job(admin_engine, closing, status="closed")
    body = refresh(client, owner, consultant)

    assert listed(body) == [keep]
    assert {item["job"]["id"]: item["status"] for item in body["items"]} == {
        keep: "shortlisted",
        turned_down: "rejected",
    }
    assert body["counts"] == {"new": 0, "shortlisted": 1, "rejected": 1}
    assert body["run"]["excluded"]["decided"] == 1
    assert body["run"]["excluded"]["open"] == 0  # a closed job isn't open, so isn't counted


def test_rejecting_needs_a_reason(client, admin_engine):
    owner = signup(client)
    open_requirement(client, owner, admin_engine)
    consultant = bench_consultant(owner)
    item = refresh(client, owner, consultant)["items"][0]

    response = client.patch(
        f"{API}/hotlist-items/{item['id']}", json={"status": "rejected"}, headers=owner.headers
    )

    assert response.status_code == 400
    assert hotlist(client, owner, consultant)["items"][0]["status"] == "new"


def test_only_consultants_being_marketed_get_a_hotlist(client, admin_engine):
    owner = signup(client)
    open_requirement(client, owner, admin_engine)
    placed = bench_consultant(owner, "Asha Rao", bench_status="placed")

    response = client.post(f"{API}/candidates/{placed}/hotlist/refresh", headers=owner.headers)

    assert response.status_code == 409
    assert "this one is placed" in response.json()["detail"]


def test_the_morning_run_ranks_every_agency_with_a_bench(client, admin_engine):
    first, second = signup(client), signup(client, agency_name="Beta Staffing")
    signup(client, agency_name="No Bench Staffing")
    consultants = []
    for account in (first, second):
        open_requirement(client, account, admin_engine)
        consultants.append((account, bench_consultant(account)))

    assert hotlists.queue_daily() == 2

    for account, consultant in consultants:
        body = hotlist(client, account, consultant)
        assert body["run"]["trigger"] == "schedule"
        assert body["run"]["status"] == "completed"
        assert len(listed(body)) == 1


def test_the_ai_reranks_the_list_and_reuses_unchanged_assessments(
    client, admin_engine, llm: FakeLLM
):
    owner = signup(client)
    senior = open_requirement(client, owner, admin_engine)
    lead = open_requirement(client, owner, admin_engine, title="Java Lead")
    consultant = bench_consultant(owner)

    def handler(text: str) -> HotlistRerankOutput:
        return HotlistRerankOutput(
            assessments=[
                CandidateAssessment(
                    key=key,
                    score=92 if "Title: Java Lead" in body else 41,
                    summary="Assessed",
                    strengths=["Java and Spring Boot on recent projects"],
                    gaps=[],
                )
                for key, body in _REQUIREMENT.findall(text)
            ]
        )

    llm.handler = handler
    body = refresh(client, owner, consultant)

    assert body["run"]["ranker"] == "ai"
    assert listed(body) == [lead, senior]
    assert [item["score"] for item in body["items"]] == [92, 41]
    calls = len(llm.calls)
    # Nothing about the consultant or the jobs changed: the stored assessments are reused.
    again = refresh(client, owner, consultant)
    assert len(llm.calls) == calls
    assert again["run"]["ranker"] == "ai" and listed(again) == [lead, senior]


def test_without_the_ai_the_list_is_ranked_by_rules_with_a_warning(client, admin_engine):
    owner = signup(client)
    open_requirement(client, owner, admin_engine)
    consultant = bench_consultant(owner)

    body = refresh(client, owner, consultant)

    assert body["run"]["ranker"] == "rules"
    assert "AI ranking isn't set up" in body["run"]["warning"]
    assert len(listed(body)) == 1
