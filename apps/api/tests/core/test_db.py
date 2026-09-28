import uuid

import pytest
from sqlalchemy import text

from app.core.db import run_after_commit
from app.core.tenancy import tenant_session


def test_after_commit_callbacks_wait_for_the_real_commit_not_a_savepoint():
    """SQLAlchemy fires after_commit when a SAVEPOINT is released too; workers must not be
    told about rows before the outer transaction commits."""
    ran: list[str] = []
    with tenant_session(uuid.uuid4()) as db:
        db.execute(text("SELECT 1"))
        run_after_commit(db, lambda: ran.append("enqueued"))
        with db.begin_nested():
            db.execute(text("SELECT 2"))
        assert ran == []
        db.commit()
    assert ran == ["enqueued"]


def test_a_savepoint_rollback_keeps_queued_callbacks_but_a_full_rollback_drops_them():
    ran: list[str] = []
    with tenant_session(uuid.uuid4()) as db:
        db.execute(text("SELECT 1"))
        run_after_commit(db, lambda: ran.append("kept"))
        with pytest.raises(ValueError), db.begin_nested():
            raise ValueError
        db.commit()
    assert ran == ["kept"]

    with tenant_session(uuid.uuid4()) as db:
        db.execute(text("SELECT 1"))
        run_after_commit(db, lambda: ran.append("dropped"))
        db.rollback()
        db.commit()
    assert ran == ["kept"]
