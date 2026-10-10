"""A known recruiting dataset for the analytics tests, written with plain SQL so every timestamp,
owner, channel and template is exactly what the hand counts in test_numbers.py assume.

Three Monday-to-Sunday weeks: W1 starts at MONDAY, W2 a week later, W3 two weeks later. The range
the tests ask for is MONDAY to MONDAY + 20 days, all in the past.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from app.modules.analytics.filters import monday_of
from tests.support import Account

TODAY = datetime.now(UTC).date()
MONDAY = monday_of(TODAY) - timedelta(days=21)
FIRST, LAST = MONDAY, MONDAY + timedelta(days=20)


def at(day: int, hour: int = 9, minute: int = 0) -> datetime:
    """`day` days after MONDAY (0 is that Monday), at the given UTC time."""
    start = datetime.combine(MONDAY, datetime.min.time(), UTC)
    return start + timedelta(days=day, hours=hour, minutes=minute)


class Dataset:
    """Ids by name, and the inserts that build the data."""

    def __init__(self, conn: Connection, owner: Account, riley: Account, sam: Account) -> None:
        self.conn = conn
        self.agency = owner.agency_id
        self.owner, self.riley, self.sam = owner.user_id, riley.user_id, sam.user_id
        self.id: dict[str, str] = {}
        self.submission_ids: dict[str, str] = {}
        self._threads: dict[tuple[str, str], str] = {}

    def insert(self, table: str, ref: str | None = None, **values: Any) -> str:
        row_id = str(uuid.uuid4())
        row = {"id": row_id, "agency_id": self.agency, **values}
        columns = ", ".join(row)
        params = ", ".join(f":{key}" for key in row)
        self.conn.execute(text(f"INSERT INTO {table} ({columns}) VALUES ({params})"), row)
        if ref:
            self.id[ref] = row_id
        return row_id

    def client(self, name: str) -> str:
        return self.insert("clients", name, name=name, name_key=name.lower())

    def job(self, name: str, client: str | None, owner: str | None, **values: Any) -> str:
        values.setdefault("received_at", at(0))
        values.setdefault("status", "active")
        values.setdefault("source", "manual")
        job_id = self.insert(
            "job_orders",
            name,
            title=f"Job {name}",
            client_id=self.id.get(client) if client else None,
            owner_user_id=owner,
            **values,
        )
        self.insert("match_runs", f"run-{name}", job_id=job_id, trigger="manual")
        return job_id

    def candidate(self, name: str) -> str:
        return self.insert(
            "candidates", name, full_name=name, name_key=name.lower(), source="csv_import"
        )

    def match(self, job: str, candidate: str, when: datetime, **values: Any) -> str:
        values.setdefault("status", "new")
        return self.insert(
            "matches",
            f"m-{job}-{candidate}",
            job_id=self.id[job],
            candidate_id=self.id[candidate],
            run_id=self.id[f"run-{job}"],
            score=values.pop("score", 70),
            scored_by="rules",
            rules_score=70,
            created_at=when,
            **values,
        )

    def template(self, name: str, channel: str) -> str:
        return self.insert("message_templates", name, name=name, channel=channel, body="Hi")

    def thread(self, candidate: str, channel: str, **values: Any) -> str:
        key = (candidate, channel)
        if key not in self._threads:
            self._threads[key] = self.insert(
                "outreach_threads",
                channel=channel,
                address=f"{candidate}-{channel}",
                candidate_id=self.id.get(candidate),
                **values,
            )
        return self._threads[key]

    def sent(
        self,
        job: str,
        candidate: str,
        channel: str,
        when: datetime,
        template: str | None = None,
        **values: Any,
    ) -> str:
        values.setdefault("kind", "outreach")
        values.setdefault("status", "sent")
        return self.insert(
            "outreach_messages",
            thread_id=self.thread(candidate, channel),
            candidate_id=self.id[candidate],
            job_id=self.id[job],
            template_id=self.id[template] if template else None,
            channel=channel,
            direction="outbound",
            body="Hello",
            to_address="x",
            sent_at=when,
            created_at=when,
            **values,
        )

    def reply(self, job: str | None, candidate: str | None, channel: str, when: datetime) -> str:
        thread = self.thread(candidate or "stranger", channel)
        return self.insert(
            "outreach_messages",
            thread_id=thread,
            candidate_id=self.id[candidate] if candidate else None,
            job_id=self.id[job] if job else None,
            channel=channel,
            direction="inbound",
            kind="inbound",
            status="received",
            body="Yes",
            to_address="x",
            created_at=when,
        )

    def screen(self, job: str, candidate: str, status: str, when: datetime | None) -> str:
        return self.insert(
            "prescreens",
            job_id=self.id[job],
            candidate_id=self.id[candidate],
            thread_id=self.thread(candidate, "sms"),
            status=status,
            expires_at=at(60),
            completed_at=when,
        )

    def submission(
        self,
        job: str,
        candidate: str,
        *,
        applied: datetime | None,
        received: datetime | None = None,
        status: str = "applied",
        by: str | None = None,
        interviewed: datetime | None = None,
        placed: datetime | None = None,
    ) -> str:
        sent = applied is not None
        return self.insert(
            "submissions",
            job_id=self.id[job],
            candidate_id=self.id[candidate],
            method="email",
            status=status,
            applied_at=applied,
            applied_by_user_id=(by or self.owner) if sent else None,
            applied_via="portal" if sent else None,
            time_to_submit_seconds=(
                int((applied - received).total_seconds()) if applied and received else None
            ),
            interviewed_at=interviewed,
            placed_at=placed,
            status_changed_at=applied or at(15),
        )

    def action(
        self,
        user: str,
        action: str,
        job: str | None,
        when: datetime,
        actor: str = "user",
        entity: str | None = None,
    ) -> str:
        return self.insert(
            "activities",
            actor_type=actor,
            actor_user_id=user if actor == "user" else None,
            entity_type=action.split(".")[0],
            entity_id=entity or str(uuid.uuid4()),
            action=action,
            metadata=json.dumps({"job_id": self.id[job]} if job else {}),
            occurred_at=when,
        )


def build(engine: Engine, owner: Account, riley: Account, sam: Account) -> Dataset:
    """The dataset the hand counts in test_numbers.py describe, in one transaction."""
    with engine.begin() as conn:
        return _build(Dataset(conn, owner, riley, sam))


def _build(d: Dataset) -> Dataset:
    for name in ("Acme", "Beta"):
        d.client(name)
    # Client job orders. J6 arrived hours ago, J7 is closed, J9 is a draft nobody has touched.
    d.job("J1", "Acme", d.riley, received_at=at(0))
    d.job("J2", "Acme", d.sam, received_at=at(1))
    d.job("J3", "Beta", d.riley, received_at=at(7))
    d.job("J4", "Beta", d.sam, received_at=at(8, 12))
    d.job("J5", "Acme", d.riley, received_at=at(15))
    d.job("J6", "Beta", d.sam, received_at=datetime.now(UTC) - timedelta(hours=2))
    d.job("J7", "Acme", d.sam, status="closed", received_at=at(3))
    d.job("J8", None, None, status="draft", received_at=at(2, 8))
    d.job("J9", "Acme", d.sam, status="draft", received_at=at(3))
    # A vendor requirement belongs to Bench Sales: nothing of it may show up.
    d.job("R1", None, d.riley, kind="external_requirement", apply_method="email", received_at=at(1))

    people = [f"c{n}" for n in range(1, 13)]
    for person in people:
        d.candidate(person)

    # --- Matched: 13 pairs in the range -----------------------------------------------------
    # J1 c1 c2 c3 c4, J2 c5 c6, J3 c1 c7 c8, J4 c9, J5 c10 c11, J8 c12. Out: J1 c12 (before the
    # range), R1 c1 (a requirement).
    d.match("J1", "c1", at(0), status="shortlisted", rank=1, score=95)
    d.match("J1", "c2", at(0, 10), rank=2, score=70)
    d.match("J1", "c3", at(1), rank=3, score=80)
    d.match("J1", "c4", at(1, 5), status="rejected", rejection_reason="other", rank=4)
    d.match("J2", "c5", at(1, 9))
    d.match("J2", "c6", at(1, 9), contacted_at=at(2), contact_channel="phone", status="contacted")
    d.match("J3", "c1", at(7), rank=1, score=90)
    d.match("J3", "c7", at(7), rank=None)
    d.match("J3", "c8", at(8), rank=2, score=60)
    d.match("J4", "c9", at(8, 14))
    d.match("J5", "c10", at(15), rank=1, score=88)
    d.match("J5", "c11", at(15), rank=2, score=61)
    d.match("J8", "c12", at(2, 9))
    d.match("J1", "c12", at(-5))
    d.match("R1", "c1", at(1))

    # --- Outreach sent --------------------------------------------------------------------
    for name, channel in (("T1", "sms"), ("T2", "email"), ("T3", "sms")):
        d.template(name, channel)
    d.sent("J1", "c1", "sms", at(0, 11), "T1")
    d.sent("J1", "c1", "email", at(0, 11, 5), "T2")
    d.sent("J1", "c2", "sms", at(0, 12), "T1")
    d.sent("J1", "c2", "sms", at(2, 12), "T3")  # a follow-up to the same pair
    d.sent("J1", "c3", "email", at(1, 10), "T2")
    d.sent("J1", "c4", "sms", at(1, 11), "T3")
    d.sent("J2", "c5", "sms", at(1, 13), "T1")
    d.sent("J3", "c1", "sms", at(7, 11), "T1")
    d.sent("J3", "c7", "email", at(7, 11), "T2")
    d.sent("J3", "c8", "sms", at(8, 10), "T1")
    d.sent("J4", "c9", "email", at(9, 10), "T2")
    d.sent("J5", "c10", "sms", at(15, 11), "T1")
    d.sent("J5", "c11", "sms", at(16, 11))  # no template
    # Not counted: a requirement, before the range, never delivered, and a reply to a candidate.
    d.sent("R1", "c1", "sms", at(1, 9), "T1")
    d.sent("J1", "c12", "sms", at(-3), "T1")
    d.sent("J1", "c5", "sms", at(1, 9), "T1", status="blocked", block_reason="opted_out")
    d.sent("J1", "c6", "sms", at(1, 9), "T1", status="failed")
    d.sent("J1", "c6", "sms", at(1, 9), "T1", kind="reply")

    # --- Replies --------------------------------------------------------------------------
    d.reply("J1", "c1", "sms", at(0, 13))
    d.reply("J1", "c1", "sms", at(0, 14))  # the same pair again
    d.reply("J1", "c3", "email", at(1, 12))
    d.reply("J1", "c4", "email", at(1, 13))  # answered an SMS on email
    d.reply("J2", "c5", "sms", at(1, 14))
    d.reply("J3", "c7", "email", at(7, 12))
    d.reply("J3", "c8", "sms", at(8, 11))
    d.reply("J5", "c10", "sms", at(15, 12))
    d.reply("J5", "c11", "sms", at(21, 10))  # after the range: counts for the rate, not the funnel
    d.reply(None, "c2", "sms", at(1, 9))  # about no job
    d.reply("J1", None, "sms", at(1, 9))  # from a number that is nobody's

    # --- Screened: 4 ------------------------------------------------------------------------
    d.screen("J1", "c1", "completed", at(1))
    d.screen("J2", "c5", "completed", at(2))
    d.screen("J3", "c7", "completed", at(9))
    d.screen("J5", "c10", "completed", at(16))
    d.screen("J1", "c3", "knocked_out", at(1))
    d.screen("J3", "c8", "completed", at(-2))

    # --- Submittals --------------------------------------------------------------------------
    def sub(job: str, cand: str, when: datetime, **kw: Any) -> str:
        return d.submission(job, cand, applied=when, received=_received(d, job), **kw)

    d.submission_ids = {
        "S1": sub("J1", "c1", at(0, 10), by=d.riley, interviewed=at(3), placed=at(10)),
        "S2": sub("J1", "c2", at(1, 9), by=d.riley, interviewed=at(4)),
        "S3": sub("J2", "c5", at(2, 12), by=d.sam),
        "S4": sub("J3", "c7", at(7, 9, 30), by=d.riley, interviewed=at(9), placed=at(22)),
        "S5": sub("J4", "c9", at(9, 9), by=d.sam, interviewed=at(22)),
        "S6": sub("J8", "c12", at(2, 9), by=d.owner),
        "S8": sub("J1", "c3", at(2, 9), by=d.riley, status="withdrawn"),
        "S11": sub("J3", "c8", at(15, 10), by=d.riley),
        # Not counted: a requirement's, one sent before the range, and one still waiting.
        "S9": d.submission("R1", "c1", applied=at(2), received=at(1)),
        "S10": d.submission("J1", "c4", applied=at(-1), received=at(0), by=d.riley),
        "S7": d.submission("J5", "c10", applied=None, status="pending_approval"),
    }

    # --- Conversations waiting, and the activity log -------------------------------------------
    waiting = d.thread("c10", "sms")
    d.conn.execute(
        text(
            "UPDATE outreach_threads SET needs_reply = true, last_label = 'interested',"
            " last_inbound_at = :t, owner_user_id = :u WHERE id = :id"
        ),
        {"t": at(15, 12), "u": d.riley, "id": waiting},
    )
    d.conn.execute(
        text("UPDATE outreach_threads SET needs_reply = true, owner_user_id = :u WHERE id = :id"),
        {"u": d.sam, "id": d.thread("c5", "sms")},
    )
    _work(d)
    return d


def _received(d: Dataset, job: str) -> datetime:
    return d.conn.execute(
        text("SELECT received_at FROM job_orders WHERE id = :id"), {"id": d.id[job]}
    ).scalar_one()


def _work(d: Dataset) -> None:
    """What the team logged: Riley and Sam on client jobs, plus noise that must not count."""
    for job, count in (("J1", 5), ("J3", 2)):
        for n in range(count):
            d.action(d.riley, "outreach_message.queued", job, at(1, n))
    for n in range(2):
        d.action(d.riley, "match.shortlisted", "J1", at(1, n))
    d.action(d.riley, "match.rejected", "J3", at(8))
    for n in range(3):
        d.action(d.riley, "submittal.created", "J1", at(2, n))
    for n in range(2):
        d.action(d.riley, "submittal.approved", "J1", at(3, n))
    d.action(d.sam, "outreach_message.queued", "J2", at(2))
    d.action(d.sam, "match.contacted", "J4", at(9))
    # The call to c6 about J2 (the match row says contacted, the activity is what the funnel reads).
    d.action(d.sam, "match.contacted", "J2", at(2), entity=d.id["m-J2-c6"])
    d.action(d.sam, "submittal.regenerated", "J2", at(3))
    # Not counted: out of range, a requirement's, the system's, and another kind of action.
    d.action(d.riley, "outreach_message.queued", "J1", at(-2))
    d.action(d.riley, "match.shortlisted", "R1", at(2))
    d.action(d.riley, "outreach_message.queued", "J1", at(2), actor="system")
    d.action(d.riley, "job.updated", "J1", at(2))
