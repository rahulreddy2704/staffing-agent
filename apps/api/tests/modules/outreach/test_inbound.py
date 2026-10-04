"""Done-when: STOP immediately blocks all future SMS to that number. Replies land in their
thread, classified; delivery updates, email replies and unsubscribes."""

import uuid

from app.modules.integrations.inbound_sms import signature
from app.modules.outreach import delivery
from app.modules.outreach.classify import ReplyClassification
from tests.modules.jobs.helpers import WEBHOOK_SECRET, email_fields, post_email
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import (
    AGENCY_NUMBER,
    JAVA,
    SMS_SECRET,
    candidates,
    contact,
    matched_job,
    messages,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, execute_as_owner, signup


def _contacted(client, sent, count=1):
    owner = signup(client)
    ready(client, owner)
    ids = candidates(owner, count)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    assert len(sent.sms) == count
    return owner, job, ids


def test_stop_blocks_every_later_text_to_that_number(client, sent, admin_engine, clock):
    owner, job, (candidate_id,) = _contacted(client, sent)
    phone = phone_of(admin_engine, candidate_id)
    # A text held for quiet hours, queued before the STOP arrives.
    clock.now = clock.now.replace(hour=8)
    other = matched_job(client, owner, title="Java Engineer")
    assert contact(client, owner, other["id"])["counts"]["scheduled"] == 1
    clock.now = clock.now.replace(hour=17)

    response = text_in(client, phone, "STOP", sid="SM-stop-1")
    assert response.status_code == 200 and "<Response>" in response.text

    candidate = rows(admin_engine, "SELECT sms_opt_in FROM candidates WHERE id=:i", i=candidate_id)
    assert candidate[0]["sms_opt_in"] is False
    statuses = [m["status"] for m in messages(admin_engine, owner.agency_id)]
    assert statuses.count("blocked") == 1  # the held text was cancelled
    # A duplicate record with the same number and fresh consent is blocked too.
    add_candidate(owner, "Casey Again", skills=JAVA, sms_opt_in=True)
    sql = "UPDATE candidates SET phones = ARRAY[:p] WHERE full_name = 'Casey Again'"
    execute_as_owner(admin_engine, sql, p=phone)
    third = matched_job(client, owner, title="Backend Java Developer")
    plan = contact(client, owner, third["id"], channel="sms", dry_run=True)
    assert {e["block_reason"] for e in plan["entries"]} == {"opted_out"}
    delivery.dispatch_due(clock.now.replace(hour=23))
    assert len(sent.sms) == 1  # nothing after the STOP

    # Replies to the thread are refused too, until the candidate texts START.
    thread = client.get(f"{API}/inbox/threads", headers=owner.headers).json()["items"][0]
    refused = client.post(
        f"{API}/inbox/threads/{thread['id']}/messages",
        json={"body": "Sorry!"},
        headers=owner.headers,
    )
    assert refused.status_code == 400
    text_in(client, phone, "START", sid="SM-start-1")
    consent = rows(
        admin_engine,
        "SELECT sms_opt_in, sms_consent_source, sms_consent_by_user_id FROM candidates"
        " WHERE id = :i",
        i=candidate_id,
    )
    assert consent == [
        {"sms_opt_in": True, "sms_consent_source": "inbound_text", "sms_consent_by_user_id": None}
    ]
    reply = client.post(
        f"{API}/inbox/threads/{thread['id']}/messages",
        json={"body": "Welcome back"},
        headers=owner.headers,
    )
    assert reply.status_code == 201, reply.text
    assert sent.sms[-1].body == "Welcome back"


def test_a_reply_is_threaded_and_classified(client, sent, admin_engine, llm):
    owner, job, (candidate_id,) = _contacted(client, sent)
    phone = phone_of(admin_engine, candidate_id)
    llm.handler = lambda text: ReplyClassification(
        label="interested", confidence=0.93, reason="Wants a call"
    )
    text_in(client, phone, "Yes! Call me after 5", sid="SM-reply-1")
    listing = client.get(f"{API}/inbox/threads?view=needs_reply", headers=owner.headers).json()
    assert listing["counts"]["interested"] == 1 and listing["counts"]["unread"] == 1
    item = listing["items"][0]
    assert item["candidate"]["id"] == candidate_id and item["job"]["id"] == job["id"]
    assert item["last_label"] == "interested"
    detail = client.get(f"{API}/inbox/threads/{item['id']}", headers=owner.headers).json()
    # The pre-screen link (C5) follows an interested reply.
    assert [m["direction"] for m in detail["messages"]] == ["outbound", "inbound", "outbound"]
    assert detail["messages"][1]["body"] == "Yes! Call me after 5"
    assert detail["messages"][1]["label_source"] == "ai"
    match = client.get(f"{API}/jobs/{job['id']}/matches", headers=owner.headers).json()["items"][0]
    assert match["response"] == "interested"
    rows_ = client.get(f"{API}/jobs/{job['id']}/outreach", headers=owner.headers).json()["items"]
    assert rows_[0]["label"] == "interested" and rows_[0]["replies"] == 1

    # A reply within 24 hours skips the limits; reading clears the unread count.
    assert (
        client.post(f"{API}/inbox/threads/{item['id']}/read", headers=owner.headers).status_code
        == 204
    )
    reply = client.post(
        f"{API}/inbox/threads/{item['id']}/messages",
        json={"body": "Great, talk at 5:30"},
        headers=owner.headers,
    )
    assert reply.json()["kind"] == "reply"


def test_without_the_ai_simple_rules_sort_replies(client, sent, admin_engine):
    owner, job, (candidate_id,) = _contacted(client, sent)
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "Not interested, thanks", sid="SM-rules-1")
    replies = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "inbound"]
    assert replies[0]["label"] == "not_interested" and replies[0]["label_source"] == "rules"


def test_an_opt_out_in_words_blocks_and_a_recruiter_can_correct_the_ai(
    client, sent, admin_engine, llm
):
    owner, job, (candidate_id,) = _contacted(client, sent)
    phone = phone_of(admin_engine, candidate_id)
    llm.handler = lambda text: ReplyClassification(
        label="opt_out", confidence=0.7, reason="Asked to stop"
    )
    text_in(client, phone, "stop by the office tomorrow?", sid="SM-misread")
    assert (
        rows(admin_engine, "SELECT count(*) n FROM contact_suppressions WHERE lifted_at IS NULL")[
            0
        ]["n"]
        == 1
    )
    reply = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "inbound"][0]
    fixed = client.patch(
        f"{API}/outreach/messages/{reply['id']}", json={"label": "question"}, headers=owner.headers
    )
    assert fixed.status_code == 200 and fixed.json()["label_source"] == "recruiter"
    assert (
        rows(admin_engine, "SELECT count(*) n FROM contact_suppressions WHERE lifted_at IS NULL")[
            0
        ]["n"]
        == 0
    )
    assert rows(admin_engine, "SELECT sms_opt_in FROM candidates WHERE id=:i", i=candidate_id)[0][
        "sms_opt_in"
    ]

    # A STOP keyword can't be undone by the recruiter.
    text_in(client, phone, "stop", sid="SM-stop-2")
    stop = [
        m
        for m in messages(admin_engine, owner.agency_id)
        if m["provider_message_id"] == "SM-stop-2"
    ][0]
    refused = client.patch(
        f"{API}/outreach/messages/{stop['id']}", json={"label": "interested"}, headers=owner.headers
    )
    assert refused.status_code == 400


def test_duplicates_unknown_numbers_and_the_secret(client, sent, admin_engine):
    owner, job, (candidate_id,) = _contacted(client, sent)
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "Who is this?", sid="SM-dup")
    text_in(client, phone, "Who is this?", sid="SM-dup")
    text_in(client, "+15125559999", "Hi, saw your ad", sid="SM-unknown")
    text_in(client, phone, "To nobody", sid="SM-elsewhere", to="+15125550199")
    inbound = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "inbound"]
    assert sorted(m["provider_message_id"] for m in inbound) == ["SM-dup", "SM-unknown"]
    unknown = client.get(f"{API}/inbox/threads?view=unknown", headers=owner.headers).json()
    assert unknown["items"][0]["candidate"] is None
    fields = {"MessageSid": "SM-x", "From": phone, "To": AGENCY_NUMBER, "Body": "hi"}
    assert client.post(f"{API}/inbound/sms/wrong-secret", data=fields).status_code == 404


def test_twilio_signatures_are_checked(client, sent, configure, admin_engine):
    owner, job, (candidate_id,) = _contacted(client, sent)
    configure(
        sms_backend="twilio",
        twilio_account_sid="AC123",
        twilio_auth_token="tok",
        public_api_url="https://api.example.com",
    )
    fields = {
        "MessageSid": "SM-signed",
        "From": phone_of(admin_engine, candidate_id),
        "To": AGENCY_NUMBER,
        "Body": "Yes",
    }
    url = f"https://api.example.com{API}/inbound/sms/{SMS_SECRET}"
    bad = client.post(
        f"{API}/inbound/sms/{SMS_SECRET}", data=fields, headers={"X-Twilio-Signature": "nope"}
    )
    assert bad.status_code == 404
    good = client.post(
        f"{API}/inbound/sms/{SMS_SECRET}",
        data=fields,
        headers={"X-Twilio-Signature": signature(url, list(fields.items()), "tok")},
    )
    assert good.status_code == 200


def test_delivery_updates_and_carrier_opt_outs(client, sent, admin_engine):
    owner, job, ids = _contacted(client, sent, count=2)
    stored = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "outbound"]
    status = f"{API}/inbound/sms-status/{SMS_SECRET}"
    delivered = {
        "MessageSid": stored[0]["provider_message_id"],
        "MessageStatus": "delivered",
        "From": AGENCY_NUMBER,
    }
    failed = {
        "MessageSid": stored[1]["provider_message_id"],
        "MessageStatus": "undelivered",
        "ErrorCode": "21610",
        "From": AGENCY_NUMBER,
    }
    assert client.post(status, data=delivered).status_code == 204
    assert client.post(status, data=failed).status_code == 204
    after = {m["id"]: m for m in messages(admin_engine, owner.agency_id)}
    assert after[stored[0]["id"]]["status"] == "delivered"
    assert after[stored[1]["id"]]["status"] == "failed"
    reasons = rows(admin_engine, "SELECT reason FROM contact_suppressions")
    assert reasons == [{"reason": "carrier"}]


def test_email_replies_and_unsubscribes(client, sent, admin_engine, configure, llm):
    configure(inbound_webhook_secret=WEBHOOK_SECRET)
    owner = signup(client)
    ready(client, owner)
    add_candidate(owner, "Mail Only", skills=JAVA)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    email = sent.email[0]
    llm.handler = lambda text: ReplyClassification(
        label="question", confidence=0.9, reason="Asks rate"
    )
    fields = email_fields(
        email.reply_to,
        "What's the rate?\n\nOn Mon, Sep 28, 2026 Olivia wrote:\n> Hi Mail",
        headers=f"Message-ID: <reply-{uuid.uuid4().hex}@mail.example>\n",
    )
    assert post_email(client, fields).json() == {"status": "stored"}
    reply = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "inbound"][0]
    assert reply["body"] == "What's the rate?" and reply["job_id"] is not None
    assert reply["label"] == "question"

    token = email.headers["List-Unsubscribe"].split("unsubscribe+")[1].split("@")[0]
    page = client.get(f"{API}/unsubscribe/{token}").json()
    assert page == {
        "agency_name": "Acme Staffing",
        "address": page["address"],
        "unsubscribed": False,
    }
    assert page["address"].startswith("ma…@")
    assert client.post(f"{API}/unsubscribe/{token}").json()["unsubscribed"] is True
    opted = rows(admin_engine, "SELECT email_opt_out FROM candidates WHERE full_name='Mail Only'")
    assert opted[0]["email_opt_out"] is True
    assert client.get(f"{API}/unsubscribe/{'0' * 32}").status_code == 404


def test_a_reply_whose_classify_task_was_lost_is_labelled_by_the_dispatcher(
    client, sent, admin_engine, clock
):
    owner, job, (candidate_id,) = _contacted(client, sent)
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "Not interested, thanks", sid="SM-lost-1")
    # The broker was down at commit: the reply is stored without a label.
    execute_as_owner(
        admin_engine,
        "UPDATE outreach_messages SET label = NULL, label_source = NULL, label_confidence = NULL,"
        " updated_at = :t WHERE direction = 'inbound'",
        t=clock.now.replace(hour=1),
    )
    assert delivery.dispatch_due(clock.now) >= 1
    reply = [m for m in messages(admin_engine, owner.agency_id) if m["direction"] == "inbound"][0]
    assert reply["label"] == "not_interested"
