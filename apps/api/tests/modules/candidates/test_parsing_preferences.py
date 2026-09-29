"""Visa and location preferences from resumes (BS0): kept only when the resume states them."""

from datetime import date

from app.modules.candidates import parsing
from app.modules.candidates.models import WorkAuthorization
from tests.modules.candidates.helpers import (
    answer_by_name,
    docx_bytes,
    list_candidates,
    parsed_resume,
    resume_text,
    upload,
)
from tests.support import API, signup

TODAY = date(2026, 9, 29)
STATEMENTS = (
    "Open to relocation anywhere in the US.\n"
    "Seeking remote roles only.\n"
    "Preferred locations: Dallas, TX; Austin, TX"
)


def preferences(**overrides):
    values = {
        "work_authorization": "stem_opt_ead",
        "work_authorization_statement": "STEM OPT EAD valid through 2027",
        "relocation_ok": True,
        "relocation_statement": "Open to relocation anywhere in the US",
        "remote_only": True,
        "remote_statement": "Seeking remote roles only",
        "preferred_locations": ["Dallas, TX", "Austin, TX"],
    }
    return parsed_resume(**(values | overrides))


def test_stated_preferences_are_kept():
    parsed = preferences()
    text = resume_text(parsed, extra=STATEMENTS + "\n" + parsed.work_authorization_statement)
    grounded, dropped = parsing.ground(parsed, text)
    assert dropped == []
    assert grounded.relocation_ok is True and grounded.remote_only is True
    assert grounded.preferred_locations == ["Dallas, TX", "Austin, TX"]


def test_preferences_the_resume_doesnt_state_are_dropped():
    parsed = preferences(preferred_locations=["Dallas, TX", "Seattle, WA"])
    # The text never mentions relocation, remote work or Seattle.
    text = resume_text(
        parsed, extra="Preferred locations: Dallas, TX\n" + parsed.work_authorization_statement
    )
    grounded, dropped = parsing.ground(parsed, text)
    assert (grounded.relocation_ok, grounded.relocation_statement) == (None, None)
    assert (grounded.remote_only, grounded.remote_statement) == (None, None)
    assert grounded.preferred_locations == ["Dallas, TX"]
    assert {"relocation_ok", "remote_only", "preferred_locations"} <= set(dropped)


def test_preferences_become_candidate_fields():
    fields = parsing.candidate_fields(preferences(relocation_ok=False), TODAY)
    assert fields["work_authorization"] is WorkAuthorization.STEM_OPT_EAD
    assert fields["relocation_ok"] is False
    assert fields["remote_only"] is True
    assert fields["preferred_locations"] == ["Dallas, TX", "Austin, TX"]
    # Silence about remote work leaves the field alone rather than setting it to False.
    assert parsing.candidate_fields(preferences(remote_only=None), TODAY)["remote_only"] is None


def test_an_uploaded_resume_fills_the_preferences_and_edits_win_later(client, llm):
    account = signup(client)
    first = preferences(full_name="Priya Nair")
    answer_by_name(llm, first)
    text = resume_text(first, extra=STATEMENTS + "\n" + first.work_authorization_statement)
    response = upload(client, account, ("priya.docx", docx_bytes(text)))
    assert response.status_code == 201, response.text
    [candidate] = list_candidates(client, account)["items"]  # parsed inline
    candidate_id = candidate["id"]
    url = f"{API}/candidates/{candidate_id}"
    body = client.get(url, headers=account.headers).json()
    assert body["work_authorization"] == "stem_opt_ead"
    assert (body["relocation_ok"], body["remote_only"]) == (True, True)
    assert body["preferred_locations"] == ["Dallas, TX", "Austin, TX"]

    # A recruiter corrects relocation; a newer resume adds a location but can't undo the edit.
    client.patch(url, json={"relocation_ok": False}, headers=account.headers)
    newer = first.model_copy(
        update={"preferred_locations": ["Houston, TX"], "summary": "Updated summary for 2026."}
    )
    answer_by_name(llm, newer)
    text = resume_text(
        newer, extra=STATEMENTS + "\nPreferred: Houston, TX\n" + newer.work_authorization_statement
    )
    response = client.post(
        f"{url}/resumes",
        files={"file": ("priya-2026.docx", docx_bytes(text), "application/octet-stream")},
        headers=account.headers,
    )
    assert response.status_code == 201, response.text
    body = client.get(url, headers=account.headers).json()
    assert body["relocation_ok"] is False
    assert body["preferred_locations"] == ["Dallas, TX", "Austin, TX", "Houston, TX"]
