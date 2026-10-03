"""Opt-outs at the edges: a STOP during a send, a correction after a STOP, aliases, retries
that could double-send, and provider webhooks that race."""

from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.ai.llm import LLMNotConfiguredError
from app.modules.integrations.inbound_sms import InboundSms
from app.modules.integrations.sms_sender import SmsDeliveryError, SmsUncertainError
from app.modules.outreach import delivery, inbound
from app.modules.outreach.classify import ReplyClassification
from tests.modules.jobs.helpers import WEBHOOK_SECRET, email_fields, post_email
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import (
    AGENCY_NUMBER,
    JAVA,
    candidates,
    contact,
    matched_job,
    messages,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, signup


def _active(admin_engine):
    return rows(
        admin_engine,
        "SELECT channel, address, reason FROM contact_suppressions WHERE lifted_at IS NULL",
    )


def _consent(admin_engine, candidate_id):
    return rows(admin_engine, "SELECT sms_opt_in FROM candidates WHERE id = :i", i=candidate_id)[0][
        "sms_opt_in"
    ]


def _outbound(admin_engine, agency_id):
    return [m for m in messages(admin_engine, agency_id) if m["direction"] == "outbound"]


def _reply(admin_engine, agency_id, sid):
    return next(m for m in messages(admin_engine, agency_id) if m["provider_message_id"] == sid)


def test_a_stop_after_an_ai_opt_out_survives_the_recruiters_correction(
    client, sent, admin_engine, llm
):
    owner = signup(client)
    ready(client, owner)
    (cid,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"], personalize=False)
    phone = phone_of(admin_engine, cid)
    llm.handler = lambda _: ReplyClassification(label="opt_out", confidence=0.9, reason="x")
    text_in(client, phone, "please stop texting me", sid="SM-ai-optout")
    text_in(client, phone, "STOP", sid="SM-keyword-stop")
    assert _active(admin_engine) == [{"channel": "sms", "address": phone, "reason": "stop"}]

    ai_reply = _reply(admin_engine, owner.agency_id, "SM-ai-optout")
    corrected = client.patch(
        f"{API}/outreach/messages/{ai_reply['id']}",
        json={"label": "question"},
        headers=owner.headers,
    )

    assert corrected.status_code == 200, corrected.text
    assert len(_active(admin_engine)) == 1  # the STOP still blocks the number
    assert _consent(admin_engine, cid) is False
    llm.handler = None
    other = matched_job(client, owner, title="Java Engineer")
    contact(client, owner, other["id"], expect=400, channel="sms", personalize=False)
    assert len(sent.sms) == 1


def test_a_correction_restores_only_consent_the_candidate_gave(client, sent, admin_engine, llm):
    owner = signup(client)
    ready(client, owner)
    agreed = add_candidate(owner, "Agreed Texts", skills=JAVA, sms_opt_in=True)
    never = add_candidate(owner, "Never Agreed", skills=JAVA, sms_opt_in=False)
    llm.handler = lambda _: ReplyClassification(label="opt_out", confidence=0.9, reason="x")
    for candidate_id, sid in ((agreed, "SM-a"), (never, "SM-n")):
        text_in(client, phone_of(admin_engine, candidate_id), "leave me alone", sid=sid)
    assert _consent(admin_engine, agreed) is False

    for sid in ("SM-a", "SM-n"):
        reply = _reply(admin_engine, owner.agency_id, sid)
        response = client.patch(
            f"{API}/outreach/messages/{reply['id']}",
            json={"label": "not_interested"},
            headers=owner.headers,
        )
        assert response.status_code == 200, response.text

    assert _active(admin_engine) == []
    assert _consent(admin_engine, agreed) is True  # the AI's mistake is undone
    assert _consent(admin_engine, never) is False  # but no consent is invented


def test_a_stop_while_the_ai_writes_the_note_blocks_the_text(client, sent, admin_engine, llm):
    owner = signup(client)
    ready(client, owner)
    (cid,) = candidates(owner, 1)
    phone = phone_of(admin_engine, cid)
    job = matched_job(client, owner)

    def stop_arrives(_):
        inbound.receive_sms(InboundSms("SM-stop-race", phone, AGENCY_NUMBER, "STOP", 0))
        return LLMNotConfiguredError("no note")

    llm.handler = stop_arrives
    contact(client, owner, job["id"], channel="sms", personalize=True)

    assert sent.sms_to(phone) == []
    [outbound] = _outbound(admin_engine, owner.agency_id)
    assert (outbound["status"], outbound["block_reason"]) == ("blocked", "opted_out")


def test_a_stop_between_attempts_stops_the_retry(client, sent, admin_engine, monkeypatch):
    owner = signup(client)
    ready(client, owner)
    (cid,) = candidates(owner, 1)
    phone = phone_of(admin_engine, cid)
    job = matched_job(client, owner)
    attempts = []

    class Flaky:
        def send(self, message):
            attempts.append(message)
            inbound.receive_sms(InboundSms("SM-stop-mid", phone, AGENCY_NUMBER, "STOP", 0))
            raise SmsDeliveryError("Couldn't reach Twilio")

    monkeypatch.setattr(delivery, "get_sms_sender", lambda: Flaky())
    contact(client, owner, job["id"], channel="sms", personalize=False)

    assert len(attempts) == 1  # not retried after the STOP
    [outbound] = _outbound(admin_engine, owner.agency_id)
    assert (outbound["status"], outbound["block_reason"]) == ("blocked", "opted_out")


def test_a_maybe_sent_text_is_never_sent_again(client, sent, admin_engine, monkeypatch):
    owner = signup(client)
    ready(client, owner)
    candidates(owner, 1)
    job = matched_job(client, owner)
    attempts = []

    class Timeout:
        def send(self, message):
            attempts.append(message)
            raise SmsUncertainError("Twilio didn't answer (ReadTimeout); the text may have gone")

    monkeypatch.setattr(delivery, "get_sms_sender", lambda: Timeout())
    contact(client, owner, job["id"], channel="sms", personalize=False)

    assert len(attempts) == 1
    [outbound] = messages(admin_engine, owner.agency_id)
    # Counted as sent (limits, already contacted), with a note that it wasn't confirmed.
    assert outbound["status"] == "sent"
    assert outbound["error"].startswith("Not confirmed:")
    again = contact(client, owner, job["id"], expect=400, channel="sms", personalize=False)
    assert "None of these candidates" in again["detail"]
    assert len(attempts) == 1


def test_an_email_stop_from_an_alias_blocks_the_address_we_write_to(
    client, sent, admin_engine, configure
):
    configure(inbound_webhook_secret=WEBHOOK_SECRET)
    owner = signup(client)
    ready(client, owner)
    add_candidate(owner, "Mail Only", skills=JAVA)
    job = matched_job(client, owner)
    contact(client, owner, job["id"], personalize=False)
    first = sent.email[0]

    # The reply comes from another address of theirs (the helper's sam@northstar.example).
    stored = post_email(client, email_fields(first.reply_to, "STOP"))

    assert stored.json() == {"status": "stored"}
    blocked = {row["address"] for row in _active(admin_engine)}
    assert blocked == {first.to, "sam@northstar.example"}
    other = matched_job(client, owner, title="Java Engineer")
    contact(client, owner, other["id"], expect=400, personalize=False)
    assert len(sent.email) == 1


def test_yes_does_not_resubscribe_an_email_address(client, sent, admin_engine, configure):
    configure(inbound_webhook_secret=WEBHOOK_SECRET)
    owner = signup(client)
    ready(client, owner)
    add_candidate(owner, "Mail Only", skills=JAVA)
    job = matched_job(client, owner)
    contact(client, owner, job["id"], personalize=False)
    first = sent.email[0]
    token = first.text.rsplit("/u/", 1)[1].split()[0]
    assert client.post(f"{API}/unsubscribe/{token}").status_code == 200

    post_email(client, email_fields(first.reply_to, "yes", **{"from": f"Mail Only <{first.to}>"}))

    assert [row["address"] for row in _active(admin_engine)] == [first.to]


def test_a_reply_is_stored_once_even_when_retries_race(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    (cid,) = candidates(owner, 1)
    text_in(client, phone_of(admin_engine, cid), "Interested", sid="SM-once")
    [stored] = messages(admin_engine, owner.agency_id)

    copy = (
        "INSERT INTO outreach_messages (id, agency_id, thread_id, candidate_id, channel,"
        " direction, kind, status, body, to_address, provider_message_id)"
        " SELECT gen_random_uuid(), agency_id, thread_id, candidate_id, channel, direction,"
        " kind, status, body, to_address, provider_message_id FROM outreach_messages"
        " WHERE id = :id"
    )
    with pytest.raises(IntegrityError), admin_engine.begin() as conn:
        conn.execute(text(copy), {"id": stored["id"]})


def test_only_a_retried_delivery_counts_as_a_duplicate():
    def clash(constraint):
        orig = SimpleNamespace(diag=SimpleNamespace(constraint_name=constraint))
        return IntegrityError("INSERT ...", {}, orig)  # type: ignore[arg-type]

    assert inbound._duplicate(clash("uq_outreach_messages_inbound_provider_id"))
    # Two different texts creating the same thread (or opt-out) at once must be retried by
    # the provider, not dropped as a duplicate.
    assert not inbound._duplicate(clash("uq_outreach_threads_address"))
    assert not inbound._duplicate(clash("uq_contact_suppressions_active"))
