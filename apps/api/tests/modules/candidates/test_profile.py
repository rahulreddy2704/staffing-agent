"""The candidate profile: parsed sections, recruiter edits and the activity timeline."""

import pytest

from tests.modules.candidates.helpers import list_candidates, parsed_resume, upload_people
from tests.support import API, activity_rows, invite_and_accept, signup


@pytest.fixture
def owner(client):
    return signup(client)


@pytest.fixture
def jane(client, owner, llm) -> str:
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    return list_candidates(client, owner)["items"][0]["id"]


def patch(client, account, candidate_id, body):
    return client.patch(f"{API}/candidates/{candidate_id}", json=body, headers=account.headers)


def test_the_profile_has_parsed_sections_from_the_current_resume(client, owner, jane):
    detail = client.get(f"{API}/candidates/{jane}", headers=owner.headers).json()
    assert [j["company"] for j in detail["profile"]["work_history"]] == [
        "Northwind Labs",
        "Contoso Systems",
    ]
    assert detail["profile"]["education"][0]["institution"] == "University of Texas at Austin"
    assert detail["profile"]["certifications"] == []
    assert detail["resumes"][0]["status"] == "parsed"
    # Parsing a resume never gives SMS consent.
    assert (detail["sms_opt_in"], detail["email_opt_out"]) == (False, False)
    assert detail["sms_consent_source"] is None


def test_an_edit_is_normalized_logged_and_locked_against_later_parses(
    client, owner, jane, llm, admin_engine, embedder
):
    response = patch(
        client,
        owner,
        jane,
        {
            "title": "Principal Engineer",
            "emails": ["Jane@Example.com", "jane.alt@example.net"],
            "phones": ["512.555.0142"],
            "state": "texas",
            "skills": ["Python", "python", "Rust"],
            "rate_expectation": "95.00",
            "rate_unit": "hour",
            "work_authorization": "us_citizen",
            "sms_opt_in": True,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["emails"] == ["jane@example.com", "jane.alt@example.net"]
    assert (body["state"], body["skills"], body["rate_expectation"]) == (
        "TX",
        ["Python", "Rust"],
        "95.00",
    )
    assert (body["sms_consent_source"], bool(body["sms_consent_at"])) == ("manual", True)
    assert set(body["edited_fields"]) == {
        "title",
        "emails",
        "skills",
        "rate_expectation",
        "work_authorization",
        "sms_opt_in",
    }  # phones and state ("texas" is TX already) didn't actually change
    updated = [
        r
        for r in activity_rows(admin_engine, owner.agency_id)
        if r["action"] == "candidate.updated"
    ]
    assert len(updated) == 1 and "phones" not in updated[0]["metadata"]["fields"]
    assert updated[0]["actor_user_id"] == owner.user_id
    assert len(embedder.calls) == 2  # after the parse, and again for the new title and skills

    # A newer resume doesn't overwrite what the recruiter set.
    upload_people(
        client, owner, llm, parsed_resume("Jane Doe", current_title="Staff Engineer", skills=["Go"])
    )
    detail = client.get(f"{API}/candidates/{jane}", headers=owner.headers).json()
    assert detail["title"] == "Principal Engineer"
    assert detail["skills"] == ["Python", "Rust"]


def test_editing_nothing_changes_nothing(client, owner, jane, admin_engine):
    before = len(activity_rows(admin_engine, owner.agency_id))
    response = patch(client, owner, jane, {"title": "Senior Software Engineer"})
    assert response.status_code == 200
    assert response.json()["edited_fields"] == []
    assert len(activity_rows(admin_engine, owner.agency_id)) == before


def test_an_email_that_belongs_to_another_candidate_is_a_conflict(client, owner, jane, llm):
    upload_people(client, owner, llm, parsed_resume("Luis Ortega"))
    response = patch(client, owner, jane, {"emails": ["luis@example.com"]})
    assert response.status_code == 409
    assert "Luis Ortega" in response.json()["detail"]


@pytest.mark.parametrize(
    "body,field",
    [
        ({"emails": ["not-an-email"]}, "emails"),
        ({"phones": ["12"]}, "phones"),
        ({"linkedin_url": "https://example.com/jane"}, "linkedin_url"),
        ({"rate_expectation": "90"}, None),
        ({"full_name": None}, None),
        ({"years_experience": 99}, "years_experience"),
        ({"status": "hired"}, "status"),
        ({"last_contacted_at": "2026-01-01"}, "last_contacted_at"),
        ({"title": "Jane\x07Doe"}, "title"),
    ],
)
def test_invalid_edits_are_rejected(client, owner, jane, body, field):
    response = patch(client, owner, jane, body)
    assert response.status_code == 422, response.text
    if field:
        assert field in {str(e["loc"][-1]) for e in response.json()["detail"]} | {
            str(e["loc"][1]) if len(e["loc"]) > 1 else "" for e in response.json()["detail"]
        }


def test_optional_fields_can_be_cleared(client, owner, jane):
    body = patch(client, owner, jane, {"summary": None, "linkedin_url": ""}).json()
    assert body["summary"] is None and body["linkedin_url"] is None


def test_any_team_member_can_view_and_edit(client, owner, jane):
    recruiter = invite_and_accept(client, owner)
    assert client.get(f"{API}/candidates/{jane}", headers=recruiter.headers).status_code == 200
    assert patch(client, recruiter, jane, {"availability": "2 weeks"}).status_code == 200


def test_the_timeline_covers_the_candidate_and_their_resumes(client, owner, jane):
    patch(client, owner, jane, {"availability": "Immediately"})
    items = client.get(f"{API}/candidates/{jane}/activity", headers=owner.headers).json()["items"]
    actions = [item["action"] for item in items]
    assert actions[0] == "candidate.updated"
    assert {"resume.uploaded", "resume.parsed", "candidate.created", "candidate.embedded"} <= set(
        actions
    )
    assert items[0]["actor"]["id"] == owner.user_id


def test_unknown_candidates_are_404(client, owner):
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"{API}/candidates/{missing}", headers=owner.headers).status_code == 404
    assert patch(client, owner, missing, {"title": "x"}).status_code == 404
    assert (
        client.get(f"{API}/candidates/{missing}/activity", headers=owner.headers).status_code == 404
    )
