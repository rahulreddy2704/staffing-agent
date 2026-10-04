"""Resume upload -> parse -> candidate, through the API. Celery tasks run inline in tests."""

from pathlib import Path

import pytest

from app.ai.llm import LLMRefusalError, LLMUnavailableError
from app.modules.candidates.tasks import PARSE_MAX_RETRIES, parse_resume
from tests.modules.candidates.helpers import (
    answer_by_name,
    docx_bytes,
    list_candidates,
    parsed_resume,
    pdf_bytes,
    resume_text,
    upload,
    upload_people,
)
from tests.support import API, actions, activity_rows, signup

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "resumes"


@pytest.fixture
def owner(client):
    return signup(client)


def get(client, account, path):
    response = client.get(f"{API}{path}", headers=account.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_batch_of_resumes_becomes_parsed_candidates(client, owner, llm, admin_engine):
    people = [parsed_resume(name) for name in ("Jane Doe", "Luis Ortega", "Grace Kim")]
    body = upload_people(client, owner, llm, *people)

    assert body["rejected"] == []
    assert body["candidate_import"]["total"] == 3
    batch = get(client, owner, f"/candidate-imports/{body['candidate_import']['id']}")
    assert (batch["status"], batch["created"], batch["queued"]) == ("completed", 3, 0)
    assert {r["status"] for r in batch["resumes"]} == {"parsed"}

    listing = list_candidates(client, owner)
    assert listing["total"] == 3
    jane = next(c for c in listing["items"] if c["full_name"] == "Jane Doe")
    assert (jane["email"], jane["phone"], jane["title"]) == (
        "jane@example.com",
        "+15125550142",
        "Senior Software Engineer",
    )
    assert jane["source"] == "resume_upload"
    assert actions(admin_engine, owner.agency_id).count("candidate.created") == 3
    parsed = [
        r for r in activity_rows(admin_engine, owner.agency_id) if r["action"] == "resume.parsed"
    ]
    assert {r["actor_type"] for r in parsed} == {"ai"}


def test_the_same_person_twice_is_merged_not_created_twice(client, owner, llm):
    """Done-when: duplicates are merged."""
    first = parsed_resume("Jane Doe", skills=["Python"])
    upload_people(client, owner, llm, first)
    # A newer resume: different phone and title, one new skill, same email.
    newer = parsed_resume(
        "Jane Doe",
        phones=["(737) 555-0100"],
        current_title="Staff Engineer",
        skills=["Python", "Go"],
    )
    upload_people(client, owner, llm, newer)

    listing = list_candidates(client, owner)
    assert listing["total"] == 1
    detail = get(client, owner, f"/candidates/{listing['items'][0]['id']}")
    assert detail["phones"] == ["+15125550142", "+17375550100"]
    assert detail["skills"] == ["Python", "Go"]
    assert detail["title"] == "Staff Engineer"  # the newer resume wins
    assert [(r["version"], r["match_reason"]) for r in detail["resumes"]] == [
        (2, "email"),
        (1, None),
    ]


@pytest.mark.parametrize(
    "variant,reason",
    [
        ({"emails": ["jane.personal@example.com"]}, "phone"),
        (
            {
                "emails": ["jd@example.net"],
                "phones": [],
                "linkedin_url": "linkedin.com/in/jane-doe-dev",
            },
            "linkedin",
        ),
        ({"full_name": "Jane A. Doe", "emails": ["jd@example.net"], "phones": []}, "name"),
    ],
)
def test_duplicates_are_found_by_phone_linkedin_or_name_and_city(
    client, owner, llm, variant, reason
):
    upload_people(
        client, owner, llm, parsed_resume("Jane Doe", linkedin_url="linkedin.com/in/jane-doe-dev")
    )
    variant = dict(variant)
    upload_people(
        client, owner, llm, parsed_resume(variant.pop("full_name", "Jane Doe"), **variant)
    )
    listing = list_candidates(client, owner)
    assert listing["total"] == 1
    detail = get(client, owner, f"/candidates/{listing['items'][0]['id']}")
    assert detail["resumes"][0]["match_reason"] == reason


def test_a_name_alone_never_merges_two_people(client, owner, llm):
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    other_city = parsed_resume(
        "Jane Doe",
        emails=["other.jane@example.net"],
        phones=[],
        location=parsed_resume().location.model_copy(update={"city": "Denver", "state": "CO"}),
        work_history=[],
    )
    upload_people(client, owner, llm, other_city)
    assert list_candidates(client, owner)["total"] == 2


def test_the_same_person_twice_in_one_batch_is_one_candidate(client, owner, llm):
    person = parsed_resume("Jane Doe")
    answer_by_name(llm, person)
    text = resume_text(person)
    response = upload(client, owner, ("jane.docx", docx_bytes(text)), ("jane.pdf", pdf_bytes(text)))
    assert response.status_code == 201
    assert list_candidates(client, owner)["total"] == 1


def test_an_identical_file_is_recorded_as_a_duplicate_without_parsing_again(client, owner, llm):
    person = parsed_resume("Jane Doe")
    answer_by_name(llm, person)
    data = docx_bytes(resume_text(person))
    upload(client, owner, ("jane.docx", data))
    second = upload(client, owner, ("jane (1).docx", data)).json()

    assert len(llm.calls) == 1
    assert second["resumes"][0]["status"] == "duplicate"
    candidate_id = list_candidates(client, owner)["items"][0]["id"]
    assert second["resumes"][0]["candidate_id"] == candidate_id


def test_unsupported_files_are_rejected_one_by_one(client, owner, llm):
    person = parsed_resume("Jane Doe")
    answer_by_name(llm, person)
    response = upload(
        client,
        owner,
        ("jane.docx", docx_bytes(resume_text(person))),
        ("notes.pdf", b"plain text, not a PDF"),
        ("old.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64),
    )
    body = response.json()
    assert [r["filename"] for r in body["rejected"]] == ["notes.pdf", "old.doc"]
    assert "Only PDF and Word" in body["rejected"][0]["reason"]
    assert len(body["resumes"]) == 1


def test_nothing_valid_means_no_import(client, owner):
    body = upload(client, owner, ("notes.pdf", b"text")).json()
    assert body["candidate_import"] is None
    assert get(client, owner, "/candidate-imports")["items"] == []


def test_too_many_files_in_one_request(client, owner):
    files = [(f"r{i}.pdf", b"%PDF-1.4") for i in range(26)]
    response = upload(client, owner, *files)
    assert response.status_code == 400
    assert "at most 25" in response.json()["detail"]


def test_a_failed_parse_shows_an_error_and_can_be_retried(client, owner, llm, admin_engine):
    """Done-when: failed parses show an error and can be retried."""
    llm.handler = lambda text: LLMRefusalError("other", None)
    person = parsed_resume("Jane Doe")
    body = upload(client, owner, ("jane.docx", docx_bytes(resume_text(person)))).json()
    resume_id = body["resumes"][0]["id"]

    failed = get(client, owner, f"/resumes/{resume_id}")
    assert failed["status"] == "failed"
    assert failed["error_message"] == "The AI couldn't parse this resume. Try again."
    assert failed["can_retry"] is True
    batch = get(client, owner, f"/candidate-imports/{body['candidate_import']['id']}")
    assert (batch["status"], batch["failed"]) == ("completed", 1)
    failed_list = get(client, owner, "/resumes?status=failed")["items"]
    assert [r["id"] for r in failed_list] == [resume_id]

    answer_by_name(llm, person)
    retried = client.post(f"{API}/resumes/{resume_id}/retry", headers=owner.headers)
    assert retried.status_code == 200
    parsed = get(client, owner, f"/resumes/{resume_id}")
    assert (parsed["status"], parsed["error_message"], parsed["attempts"]) == ("parsed", None, 2)
    assert list_candidates(client, owner)["total"] == 1
    assert {"resume.parse_failed", "resume.retry_requested", "resume.parsed"} <= set(
        actions(admin_engine, owner.agency_id)
    )

    again = client.post(f"{API}/resumes/{resume_id}/retry", headers=owner.headers)
    assert again.status_code == 409


def test_a_scanned_pdf_fails_with_an_explanation(client, owner, llm):
    body = upload(client, owner, ("scan.pdf", (FIXTURES / "no_text.pdf").read_bytes())).json()
    resume = get(client, owner, f"/resumes/{body['resumes'][0]['id']}")
    assert resume["status"] == "failed"
    assert "scanned" in resume["error_message"]
    assert llm.calls == []


def test_a_busy_ai_service_is_retried_then_reported(client, owner, llm):
    llm.handler = lambda text: LLMUnavailableError("overloaded")
    body = upload(client, owner, ("jane.docx", docx_bytes(resume_text(parsed_resume())))).json()
    resume_id = body["resumes"][0]["id"]
    # A worker would retry later with backoff (inline tasks raise Retry instead), so the
    # resume is still waiting, with no error shown yet.
    waiting = get(client, owner, f"/resumes/{resume_id}")
    assert (waiting["status"], waiting["error_message"]) == ("queued", None)

    # The last retry gives up and says why.
    parse_resume.apply(args=(owner.agency_id, resume_id), retries=PARSE_MAX_RETRIES)
    failed = get(client, owner, f"/resumes/{resume_id}")
    assert failed["status"] == "failed"
    assert "busy" in failed["error_message"]
    assert failed["can_retry"] is True


def test_without_an_api_key_the_error_says_so(client, owner, llm):
    body = upload(client, owner, ("jane.docx", docx_bytes(resume_text(parsed_resume())))).json()
    resume = get(client, owner, f"/resumes/{body['resumes'][0]['id']}")
    assert "Ask your administrator to set up AI parsing" in resume["error_message"]


def test_a_new_resume_uploaded_to_a_candidate_becomes_their_next_version(client, owner, llm):
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    candidate_id = list_candidates(client, owner)["items"][0]["id"]
    # Different contact details: no matching needed, it goes to this candidate.
    newer = parsed_resume("Jane Doe", emails=["jane.new@example.org"], phones=[])
    answer_by_name(llm, newer)
    response = client.post(
        f"{API}/candidates/{candidate_id}/resumes",
        files=[("file", ("jane-2026.pdf", pdf_bytes(resume_text(newer)), "application/pdf"))],
        headers=owner.headers,
    )
    assert response.status_code == 201, response.text
    detail = get(client, owner, f"/candidates/{candidate_id}")
    assert detail["emails"] == ["jane@example.com", "jane.new@example.org"]
    assert detail["resumes"][0]["match_reason"] == "uploaded_to_candidate"
    assert detail["resumes"][0]["version"] == 2


def test_the_original_file_can_be_viewed(client, owner, llm):
    person = parsed_resume("Jane Doe")
    answer_by_name(llm, person)
    data = pdf_bytes(resume_text(person))
    body = upload(client, owner, ("Jane Doe résumé.pdf", data)).json()
    response = client.get(f"{API}/resumes/{body['resumes'][0]['id']}/file", headers=owner.headers)
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    disposition = response.headers["content-disposition"]
    assert (
        disposition.startswith("inline;")
        and "filename*=UTF-8''Jane%20Doe%20r%C3%A9sum%C3%A9.pdf" in disposition
    )


def test_the_resume_detail_has_the_text_and_parse_but_not_internal_notes(client, owner, llm):
    body = upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    resume = get(client, owner, f"/resumes/{body['resumes'][0]['id']}")
    assert "jane@example.com" in resume["raw_text"]
    assert resume["parsed"]["full_name"] == "Jane Doe"
    assert "_dropped" not in resume["parsed"]


def test_a_batch_can_grow_across_requests(client, owner, llm):
    first = upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    import_id = first["candidate_import"]["id"]
    person = parsed_resume("Luis Ortega")
    answer_by_name(llm, person)
    second = upload(
        client, owner, ("luis.docx", docx_bytes(resume_text(person))), import_id=import_id
    ).json()
    assert second["candidate_import"]["id"] == import_id
    assert second["candidate_import"]["total"] == 2


def test_parsed_candidates_are_embedded_without_their_name(client, owner, llm, embedder):
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    assert len(embedder.calls) == 1
    text = embedder.calls[0][0]
    assert "Senior Software Engineer" in text and "Python" in text
    for private in ("Jane", "jane@example.com", "555", "Austin"):
        assert private not in text


def test_oversized_upload_requests_are_refused_before_parsing(client, owner):
    response = client.post(
        f"{API}/candidates/00000000-0000-0000-0000-000000000000/resumes",
        content=b"x" * (12 * 1024 * 1024),
        headers=owner.headers | {"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert response.status_code == 413
