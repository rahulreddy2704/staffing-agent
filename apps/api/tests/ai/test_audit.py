"""AI audit: a call with no agency is refused, every call leaves a hash-only row for its agency."""

import hashlib
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.ai.audit import SYSTEM, AiScopeMiddleware, ai_scope, current_scope, record
from app.ai.errors import MissingAgencyError
from app.ai.llm import LLMClient, LLMUnavailableError
from app.ai.prompts import Prompt
from tests.ai.test_llm import reply, status_error
from tests.support import signup
import anthropic


class FakeSDK:
    def __init__(self, response=None, error=None):
        self.response, self.error = response, error
        self.messages = self
        self.beta = self

    def create(self, **params):
        if self.error:
            raise self.error
        return self.response


PROMPT = Prompt(name="resume_parse", version=3, text="Extract the resume.")


def test_a_call_with_no_agency_in_scope_is_refused(ai_agency):
    with ai_scope(None):
        with pytest.raises(MissingAgencyError):
            LLMClient(FakeSDK(reply("hi")), model="claude-opus-5").complete(
                [{"role": "user", "content": "x"}], system=PROMPT
            )
    assert ai_agency == []


def test_the_missing_agency_error_is_not_an_llm_error():
    """Callers degrade to rules on LLMError; a call with no agency must not be quietly absorbed."""
    from app.ai.llm import LLMError

    assert not issubclass(MissingAgencyError, LLMError)


def test_each_call_leaves_a_row_with_hashes_and_no_content(ai_agency):
    body = "Jane Doe, SSN 123-45-6789"
    LLMClient(FakeSDK(reply(body)), model="claude-opus-5").complete(
        [{"role": "user", "content": "resume text"}], system=PROMPT, name="resume_parse"
    )

    (row,) = ai_agency
    assert row["status"] == "ok"
    assert row["output_hash"] == hashlib.sha256(body.encode()).hexdigest()
    assert row["input_hash"] and row["model"] == "claude-opus-5"
    assert "Jane" not in repr(row) and "123-45-6789" not in repr(row)


def test_a_failed_call_is_recorded_with_its_error(ai_agency):
    failing = FakeSDK(error=status_error(anthropic.InternalServerError, 500))

    with pytest.raises(LLMUnavailableError):
        LLMClient(failing, model="claude-opus-5").complete(
            [{"role": "user", "content": "x"}], system=PROMPT
        )

    (row,) = ai_agency
    assert row["status"] == "LLMUnavailableError" and row["output_hash"] is None


def test_the_system_scope_runs_without_a_row():
    assert record(
        scope=SYSTEM, prompt="p", model="m", status="ok", input_hash="a", output_hash=None,
        request_id=None, input_tokens=0, output_tokens=0, latency_ms=0,
    ) is None  # fmt: skip


def test_a_real_row_lands_in_the_agencys_table(client, admin_engine, monkeypatch):
    from app.ai import llm as llm_module
    from app.ai.audit import record as real_record

    owner = signup(client)
    monkeypatch.setattr(llm_module, "record", real_record)

    with ai_scope(uuid.UUID(owner.agency_id)):
        LLMClient(FakeSDK(reply("ok")), model="claude-opus-5").complete(
            [{"role": "user", "content": "x"}], system=PROMPT, name="resume_parse"
        )

    with admin_engine.connect() as conn:
        rows = conn.execute(text("SELECT agency_id::text, prompt, status FROM ai_calls")).all()
    assert [tuple(r) for r in rows] == [(owner.agency_id, "resume_parse", "ok")]


def test_the_signed_in_users_agency_reaches_a_sync_route(client):
    """A sync route runs in a worker thread; the scope must still be there when it runs."""
    owner = signup(client)
    app = FastAPI()
    app.add_middleware(AiScopeMiddleware)

    @app.get("/who")
    def who() -> str:
        return str(current_scope())

    response = TestClient(app).get("/who", headers={"Authorization": f"Bearer {owner.token}"})

    assert response.text.strip('"') == owner.agency_id


def test_a_request_without_a_token_has_no_scope():
    app = FastAPI()
    app.add_middleware(AiScopeMiddleware)

    @app.get("/who")
    def who() -> str:
        try:
            return str(current_scope())
        except MissingAgencyError:
            return "none"

    with ai_scope(None):  # the autouse fixture's scope would otherwise carry into the request
        assert TestClient(app).get("/who").text.strip('"') == "none"
