"""Done-when: filters and keyword search return correct results."""

from datetime import UTC, datetime, timedelta

import pytest

from tests.modules.candidates.helpers import (
    list_candidates,
    parsed_resume,
    upload_csv,
    upload_people,
)
from tests.support import API, execute_as_owner, signup

PEOPLE = (
    "Name,Email,Phone,Title,Location,Skills,Work Authorization,Status\n"
    'Maria Garcia,maria@example.com,(214) 555-0101,Registered Nurse,"Dallas, TX",'
    '"BLS, ACLS",US Citizen,Active\n'
    'Wei Zhang,wei@example.com,214-555-0102,Data Engineer,"Plano, TX",'
    '"Python, SQL, Spark",H-1B,Active\n'
    'Priya Raman,priya@example.com,,Software Engineer,"Austin, Texas",'
    '"Python, C++, Go",Green Card,Placed\n'
    'Tom Ruiz,tom@example.com,,Forklift Operator,"Phoenix, AZ","Forklift, OSHA 10",,Inactive\n'
    'Ana Lopez,ana@example.com,,Accountant,"Toronto, Ontario","SQL, Excel",Other,Do Not Use\n'
)


@pytest.fixture
def owner(client):
    return signup(client)


@pytest.fixture
def people(client, owner, llm):
    body = upload_csv(client, owner, PEOPLE).json()
    response = client.post(
        f"{API}/candidate-imports/{body['id']}/start",
        json={"mapping": body["preview"]["suggested_mapping"]},
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    # One candidate from a resume, whose text mentions a skill not in their skills list.
    upload_people(
        client,
        owner,
        llm,
        parsed_resume("Jane Doe", skills=["Java"], summary=None),
    )
    return owner


def names(client, account, **params) -> list[str]:
    return sorted(c["full_name"] for c in list_candidates(client, account, **params)["items"])


@pytest.mark.parametrize(
    "q,expected",
    [
        ("garcia", ["Maria Garcia"]),
        ("nurses", ["Maria Garcia"]),  # stemmed: nurses ~ Nurse
        ("engineer", ["Jane Doe", "Priya Raman", "Wei Zhang"]),
        ("python", ["Priya Raman", "Wei Zhang"]),
        ("C++", ["Priya Raman"]),
        ("forklift OR accountant", ["Ana Lopez", "Tom Ruiz"]),
        ('"data engineer"', ["Wei Zhang"]),
        ("wei@example.com", ["Wei Zhang"]),
        ("(214) 555 0102", ["Wei Zhang"]),
        ("Northwind", ["Jane Doe"]),  # only in Jane's resume text
        ("zzzz", []),
    ],
)
def test_keyword_search(client, people, q, expected):
    assert names(client, people, q=q) == expected


def test_skills_filter_requires_every_skill_case_insensitively(client, people):
    assert names(client, people, skills=["python"]) == ["Priya Raman", "Wei Zhang"]
    assert names(client, people, skills=["Python", "sql"]) == ["Wei Zhang"]


@pytest.mark.parametrize(
    "location,expected",
    [
        ("Dallas", ["Maria Garcia"]),
        ("TX", ["Jane Doe", "Maria Garcia", "Priya Raman", "Wei Zhang"]),
        ("Texas", ["Jane Doe", "Maria Garcia", "Priya Raman", "Wei Zhang"]),
        ("Austin, TX", ["Jane Doe", "Priya Raman"]),
        ("ontario", ["Ana Lopez"]),
        ("phoe", ["Tom Ruiz"]),
    ],
)
def test_location_filter(client, people, location, expected):
    assert names(client, people, location=location) == expected


def test_work_authorization_and_status_filters_match_any_value(client, people):
    assert names(client, people, work_authorization=["h1b", "green_card"]) == [
        "Priya Raman",
        "Wei Zhang",
    ]
    assert names(client, people, status=["placed", "do_not_use"]) == ["Ana Lopez", "Priya Raman"]
    assert names(client, people, status=["active"], skills=["python"]) == ["Wei Zhang"]


def test_last_contacted_filters(client, people, admin_engine):
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET last_contacted_at = now() - interval '5 days'"
        " WHERE full_name = 'Maria Garcia'",
    )
    execute_as_owner(
        admin_engine,
        "UPDATE candidates SET last_contacted_at = now() - interval '200 days'"
        " WHERE full_name = 'Wei Zhang'",
    )
    cutoff = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    assert names(client, people, contacted_since=cutoff) == ["Maria Garcia"]
    stale = names(client, people, not_contacted_since=cutoff)
    assert "Wei Zhang" in stale and "Maria Garcia" not in stale and "Tom Ruiz" in stale
    never = names(client, people, never_contacted=True)
    assert "Maria Garcia" not in never and "Wei Zhang" not in never and len(never) == 4


def test_sorting_by_surname_and_pagination(client, people):
    page1 = list_candidates(client, people, sort="name", limit=2)
    page2 = list_candidates(client, people, sort="name", limit=2, offset=2)
    assert page1["total"] == page2["total"] == 6
    assert [c["full_name"] for c in page1["items"]] == ["Jane Doe", "Maria Garcia"]
    assert [c["full_name"] for c in page2["items"]] == ["Ana Lopez", "Priya Raman"]


def test_bad_filter_values_are_rejected(client, people):
    for params in ({"status": "hired"}, {"work_authorization": "martian"}, {"limit": 500}):
        response = client.get(f"{API}/candidates", params=params, headers=people.headers)
        assert response.status_code == 422
