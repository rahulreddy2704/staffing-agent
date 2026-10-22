"""Every model call in these tests is made for one agency; the audit rows are captured in a list
(tests/ai/test_audit.py covers the real table)."""

import uuid

import pytest

from app.ai.audit import ai_scope


@pytest.fixture(autouse=True)
def ai_agency(monkeypatch):
    rows: list[dict] = []
    monkeypatch.setattr("app.ai.llm.record", lambda **kw: rows.append(kw))
    monkeypatch.setattr("app.modules.billing.usage.ai_call_allowed", lambda *_: True)
    monkeypatch.setattr("app.modules.billing.usage.record_ai_call", lambda *_: None)
    with ai_scope(uuid.uuid4()):
        yield rows
