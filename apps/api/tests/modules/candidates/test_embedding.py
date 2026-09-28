"""Candidate embeddings: what goes in, when they're refreshed, and when they're skipped."""

import uuid
from decimal import Decimal

from sqlalchemy import select

from app.core.tenancy import tenant_session
from app.modules.candidates import embedding
from app.modules.candidates.models import Candidate, CandidateEmbedding
from tests.modules.candidates.helpers import list_candidates, parsed_resume, upload_people
from tests.support import API, signup


def test_the_embedded_text_describes_skills_not_the_person():
    candidate = Candidate(
        full_name="Jane Doe",
        emails=["jane@example.com"],
        phones=["+15125550142"],
        title="Registered Nurse",
        summary="ICU nurse with trauma experience.",
        skills=["BLS", "ACLS"],
        years_experience=Decimal("6.5"),
        city="Austin",
        state="TX",
        work_authorization="us_citizen",
    )
    parsed = parsed_resume().model_dump(mode="json")
    text = embedding.embedding_text(candidate, parsed)
    assert text.splitlines()[:4] == [
        "Registered Nurse",
        "6.5 years of experience",
        "ICU nurse with trauma experience.",
        "Skills: BLS, ACLS",
    ]
    assert "Senior Software Engineer at Northwind Labs" in text
    assert "B.S. in Computer Science" in text
    for private in ("Jane", "Doe", "jane@example.com", "555", "Austin", "TX", "citizen", "2017"):
        assert private not in text


def test_embeddings_are_stored_and_skipped_when_nothing_changed(client, llm, embedder):
    owner = signup(client)
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    candidate_id = uuid.UUID(list_candidates(client, owner)["items"][0]["id"])
    agency_id = uuid.UUID(owner.agency_id)

    with tenant_session(agency_id) as db:
        row = db.scalar(select(CandidateEmbedding))
        assert row.candidate_id == candidate_id
        assert row.model == embedder.model
        assert len(row.embedding) == 1024

    assert embedding.embed_candidates(agency_id, [candidate_id]) == 0  # unchanged text
    client.patch(
        f"{API}/candidates/{candidate_id}", json={"availability": "2 weeks"}, headers=owner.headers
    )
    assert len(embedder.calls) == 1  # availability isn't embedded
    client.patch(
        f"{API}/candidates/{candidate_id}", json={"skills": ["Rust"]}, headers=owner.headers
    )
    assert len(embedder.calls) == 2
    with tenant_session(agency_id) as db:
        assert len(db.scalars(select(CandidateEmbedding)).all()) == 1


def test_without_an_embeddings_key_nothing_is_embedded(client, llm, monkeypatch):
    monkeypatch.setattr("app.modules.candidates.embedding.get_embedder", lambda: None)
    owner = signup(client)
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    with tenant_session(uuid.UUID(owner.agency_id)) as db:
        assert db.scalar(select(CandidateEmbedding)) is None
