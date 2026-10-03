"""Done-when: a candidate finishes a screen, and the summary and score appear on the job; the
link goes out when a reply is `interested`, by the same channel, under outreach's rules."""

import re
import uuid
from datetime import timedelta

from sqlalchemy import text as sql

from app.modules.outreach.classify import ReplyClassification
from tests.modules.jobs.helpers import WEBHOOK_SECRET, email_fields, post_email
from tests.modules.matching.helpers import add_candidate
from tests.modules.outreach.helpers import (
    JAVA,
    candidates,
    contact,
    matched_job,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, execute_as_owner, signup

STRONG = [
    "Yes",
    "2 weeks",
    "65/hr",
    "Yes",
    "No",
    "Yes",
    "8 years of Java, most recently a payments platform handling 2M transactions a day",
    "5 years of Spring Boot microservices for that same payments platform, REST and Kafka",
    "Designed PostgreSQL schemas and tuned slow queries for 4 years on the billing database",
    "Yes",
]


def _interested(client, sent, admin_engine, reply="Yes I'm interested", before_reply=None):
    owner = signup(client)
    ready(client, owner)
    (candidate_id,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)
    if before_reply is not None:
        before_reply()
    text_in(client, phone, reply, sid=f"SM-{uuid.uuid4().hex[:12]}")
    return owner, job, candidate_id, phone


def _token(sent, phone) -> str:
    found = re.search(r"/s/([0-9a-f]{32})", sent.sms_to(phone)[-1].body)
    assert found, sent.sms_to(phone)[-1].body
    return found.group(1)


def _say(client, token, text, expect=200) -> dict:
    response = client.post(f"{API}/screens/{token}/answers", json={"text": text})
    assert response.status_code == expect, response.text
    return response.json()


def _screens(client, owner, job_id) -> list[dict]:
    response = client.get(f"{API}/jobs/{job_id}/prescreens", headers=owner.headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_an_interested_reply_gets_the_link_and_the_finished_screen_reaches_the_job(
    client, sent, admin_engine
):
    owner, job, candidate_id, phone = _interested(client, sent, admin_engine)
    texts = sent.sms_to(phone)
    assert len(texts) == 2  # the outreach, then the link (same channel, a reply: no limits)
    assert "Next step for the Senior Java Developer role" in texts[1].body
    token = _token(sent, phone)

    screen = client.get(f"{API}/screens/{token}").json()
    assert screen["status"] == "active" and screen["total"] == 10 and screen["answered"] == 0
    assert screen["turns"][0]["body"].startswith("Hi Casey0! Thanks for your interest")
    assert "automated assistant" in screen["turns"][0]["body"]
    assert (
        screen["turns"][1]["body"] == "Are you still interested in the Senior Java Developer role?"
    )
    assert screen["options"] == ["Yes", "No"]
    assert "fit_score" not in screen and "summary" not in screen

    for text in STRONG:
        screen = _say(client, token, text)
    assert screen["status"] == "completed" and screen["answered"] == 10
    assert screen["turns"][-1]["body"].startswith("Thanks, Casey0, that's everything.")
    assert screen["options"] == []
    _say(client, token, "One more thing", expect=409)

    (result,) = _screens(client, owner, job["id"])
    assert result["candidate"]["id"] == candidate_id and result["status"] == "completed"
    assert result["fit_score"] == 100 and result["red_flags"] == [] and result["knockouts"] == []
    assert result["summary"] == [
        "Interested; can start in about 2 weeks.",
        "Rate: wants $65/hr; the job pays up to $70/hr.",
        "Authorized to work in the US; no sponsorship needed; fine with the location.",
        "Skills: solid on Java, Spring Boot, PostgreSQL.",
        "Fit 100/100, 0 red flags; agreed to be represented.",
    ]
    detail = client.get(f"{API}/prescreens/{result['id']}", headers=owner.headers).json()
    assert len(detail["turns"]) == 2 + 2 * len(STRONG)  # greeting, Q/A pairs, closing
    assert [a["key"] for a in detail["answers"]][:3] == ["interest", "availability", "rate"]
    assert detail["answers"][2]["value"] == {"amount": 65.0, "unit": "hour"}
    actions = {r["action"] for r in rows(admin_engine, "SELECT action FROM activities")}
    assert {"prescreen.created", "prescreen.link_queued", "prescreen.completed"} <= actions


def test_rate_far_above_the_max_closes_politely_and_flags(client, sent, admin_engine):
    owner, job, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    for text in ("Yes", "Right away"):
        _say(client, token, text)
    screen = _say(client, token, "I need at least $120 an hour")
    assert screen["status"] == "knocked_out"
    closing = screen["turns"][-1]["body"]
    assert "may not be the right fit" in closing and "120" not in closing
    (result,) = _screens(client, owner, job["id"])
    assert result["knockouts"] == ["rate_above_max"]
    assert "Wants $120/hr, well above the job's max of $70/hr." in result["red_flags"]
    assert result["summary"][4].startswith("Closed early: rate well above the job's max.")


def test_no_work_authorization_closes_and_an_unclear_answer_gets_one_follow_up(
    client, sent, admin_engine
):
    owner, job, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    for text in ("Yes", "a month", "70"):
        _say(client, token, text)
    screen = _say(client, token, "hmm what do you mean?")
    assert screen["status"] == "active"
    assert screen["turns"][-1]["body"] == (
        "Your recruiter will answer your questions when you talk. Sorry, I didn't quite catch "
        "that. Could you answer yes or no?"
    )
    screen = _say(client, token, "No, I'm not")
    assert screen["status"] == "knocked_out"
    (result,) = _screens(client, owner, job["id"])
    assert result["knockouts"] == ["no_work_authorization"]


def test_a_candidate_who_is_no_longer_interested_is_closed_without_a_knockout(
    client, sent, admin_engine
):
    owner, job, _, phone = _interested(client, sent, admin_engine)
    screen = _say(client, _token(sent, phone), "No, I took another job")
    assert screen["status"] == "declined"
    (result,) = _screens(client, owner, job["id"])
    assert (
        result["knockouts"] == [] and result["summary"][0] == "No longer interested in this role."
    )


def test_one_screen_per_candidate_and_job(client, sent, admin_engine):
    owner, job, _, phone = _interested(client, sent, admin_engine)
    text_in(client, phone, "Yes, really interested", sid="SM-again-1")
    assert len(sent.sms_to(phone)) == 2  # no second link while the first is open
    token = _token(sent, phone)
    _say(client, token, "No")
    text_in(client, phone, "Actually yes, interested", sid="SM-again-2")
    assert len(sent.sms_to(phone)) == 2  # never a second screen after one finished
    assert len(_screens(client, owner, job["id"])) == 1


def test_opted_out_candidates_never_get_a_link(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    (candidate_id,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)
    # Opted out after the first text (outreach's suppression list), then a stray "yes".
    text_in(client, phone, "STOP", sid="SM-stop-1")
    execute_as_owner(
        admin_engine,
        "UPDATE outreach_messages SET label = NULL, label_source = NULL WHERE body = 'STOP'",
    )
    text_in(client, phone, "Yes interested", sid="SM-yes-1")
    assert len(sent.sms_to(phone)) == 1
    (screen,) = _screens(client, owner, job["id"])
    assert screen["status"] == "cancelled" and screen["block_reason"] == "opted_out"
    token = rows(admin_engine, "SELECT token FROM prescreens")[0]["token"]
    assert client.get(f"{API}/screens/{token}").status_code == 404


def test_links_expire_and_bad_tokens_are_refused(client, sent, admin_engine, prescreen_clock):
    owner, job, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    assert client.get(f"{API}/screens/{'0' * 32}").status_code == 404
    assert client.get(f"{API}/screens/not-a-token").status_code == 404
    prescreen_clock.now += timedelta(days=8)
    assert client.get(f"{API}/screens/{token}").json()["status"] == "expired"
    _say(client, token, "Yes", expect=409)
    # A new "interested" reply after expiry starts a fresh screen.
    text_in(client, phone, "Yes, still interested", sid="SM-late-1")
    assert [s["status"] for s in _screens(client, owner, job["id"])] == ["active", "expired"]


def test_answers_are_size_capped_and_rate_limited(client, sent, admin_engine, monkeypatch):
    _, _, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    _say(client, token, "x" * 1_001, expect=422)
    monkeypatch.setattr("app.modules.prescreen.chat.MAX_PER_MINUTE", 2)
    _say(client, token, "Yes")
    _say(client, token, "Right away")
    _say(client, token, "65", expect=429)


def test_the_ai_writes_skill_questions_and_follows_up_on_vague_answers(
    client, sent, admin_engine, llm
):
    from app.modules.prescreen.answers import AnswerReview
    from app.modules.prescreen.script import SkillQuestion, SkillQuestions

    def handler(text):
        if "<reply>" in text:
            return ReplyClassification(label="interested", confidence=0.9, reason="Yes")
        if "<skills>" in text:
            return SkillQuestions(
                questions=[
                    SkillQuestion(skill="Java", question="What Java services have you built?"),
                    # Talks about pay: dropped for the template question.
                    SkillQuestion(skill="Spring Boot", question="Is the pay rate okay for you?"),
                ]
            )
        if "Java services" in text and "built a few" in text and "Payments" not in text:
            return AnswerReview(
                rating=1,
                vague=True,
                follow_up="Which Java services, and what was your part in them?",
                evidence="built a few",
                concern="",
            )
        return AnswerReview(
            rating=3, vague=False, follow_up="", evidence="Payments API", concern="Invented"
        )

    def answer_with_ai():  # matching and the first message ran without it
        llm.handler = handler

    owner, job, _, phone = _interested(client, sent, admin_engine, before_reply=answer_with_ai)
    token = _token(sent, phone)
    screen = client.get(f"{API}/screens/{token}").json()
    for text in STRONG[:6]:
        screen = _say(client, token, text)
    assert screen["turns"][-1]["body"] == "What Java services have you built?"
    screen = _say(client, token, "I built a few")
    assert screen["turns"][-1]["body"] == "Which Java services, and what was your part in them?"
    screen = _say(client, token, "Payments API in Java 17 for 3 years, Casey0 led it")
    assert screen["turns"][-1]["body"].startswith("How much hands-on experience")
    # The model never saw the candidate's name.
    reviews = [call["text"] for call in llm.calls if call["schema"] is AnswerReview]
    assert len(reviews) == 2 and "the candidate led it" in reviews[-1]
    assert all("Casey0" not in text for text in reviews)
    detail_id = _screens(client, owner, job["id"])[0]["id"]
    detail = client.get(f"{API}/prescreens/{detail_id}", headers=owner.headers).json()
    java = next(a for a in detail["answers"] if a["key"] == "skill_1")
    assert java["rating"] == 3 and java["follow_ups"] == 1
    assert detail["prompt_id"] == "prescreen_questions@v1"


def test_an_email_reply_gets_the_link_by_email(client, sent, admin_engine, configure, llm):
    configure(inbound_webhook_secret=WEBHOOK_SECRET)
    owner = signup(client)
    ready(client, owner)
    add_candidate(owner, "Mail Only", skills=JAVA)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    fields = email_fields(
        sent.email[0].reply_to,
        "Yes, I'm interested",
        headers=f"Message-ID: <reply-{uuid.uuid4().hex}@mail.example>\n",
    )
    assert post_email(client, fields).json() == {"status": "stored"}
    link = sent.email[-1]
    assert len(sent.email) == 2 and link.subject == "Next step: Senior Java Developer"
    assert re.search(r"/s/[0-9a-f]{32}", link.text) and "Unsubscribe" in link.text
    assert _screens(client, owner, job["id"])[0]["status"] == "active"


def test_settings_are_for_owners_and_admins_and_shape_the_script(client, sent, admin_engine):
    owner = signup(client)
    defaults = client.get(f"{API}/prescreen/settings", headers=owner.headers).json()
    assert defaults == {
        "auto_send": True,
        "questions": [],
        "rate_tolerance_pct": 15,
        "knockout_no_work_auth": True,
        "knockout_sponsorship": False,
        "link_days": 7,
    }
    bad = client.patch(
        f"{API}/prescreen/settings", json={"questions": ["x" * 301]}, headers=owner.headers
    )
    assert bad.status_code == 400 or bad.status_code == 422
    saved = client.patch(
        f"{API}/prescreen/settings",
        json={"questions": ["Do you have a car?"], "rate_tolerance_pct": 0},
        headers=owner.headers,
    ).json()
    assert saved["questions"] == ["Do you have a car?"] and saved["rate_tolerance_pct"] == 0
    ready(client, owner)
    (candidate_id,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)
    text_in(client, phone, "Yes interested", sid="SM-set-1")
    token = _token(sent, phone)
    assert client.get(f"{API}/screens/{token}").json()["total"] == 11
    for text in STRONG[:9]:
        screen = _say(client, token, text)
    assert screen["turns"][-1]["body"] == "Do you have a car?"


def test_a_plain_no_after_a_clarifying_reply_still_knocks_out(client, sent, admin_engine):
    # Audit M1: the follow-up's reply is read on its own, not behind the first reply.
    owner, job, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    for text in ("Yes", "a month", "70"):
        _say(client, token, text)
    assert _say(client, token, "hmm")["status"] == "active"
    assert _say(client, token, "No")["status"] == "knocked_out"
    (result,) = _screens(client, owner, job["id"])
    assert result["knockouts"] == ["no_work_authorization"]


def test_a_yes_after_a_question_or_doubt_is_read(client, sent, admin_engine):
    owner, job, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    for text in ("Yes", "a month", "70"):
        _say(client, token, text)
    _say(client, token, "What do you mean?")
    screen = _say(client, token, "Yes")
    assert screen["turns"][-1]["body"].startswith("Will you now or in the future need visa")
    _say(client, token, "not sure")
    screen = _say(client, token, "yes")
    assert screen["turns"][-1]["body"].startswith("This role is hybrid in Dallas, TX.")
    detail = client.get(
        f"{API}/prescreens/{_screens(client, owner, job['id'])[0]['id']}", headers=owner.headers
    ).json()
    values = {a["key"]: a["value"] for a in detail["answers"]}
    assert values["work_auth"] is True and values["sponsorship"] is True


def test_a_second_answer_while_one_is_being_read_is_refused_before_any_ai_call(
    client, sent, admin_engine, llm
):
    # Audit M4: the screen's row stays locked while an answer is read, so parallel posts
    # can't each start an AI call.
    from app.modules.prescreen.answers import AnswerReview

    _, _, _, phone = _interested(client, sent, admin_engine)
    token = _token(sent, phone)
    for text in STRONG[:6]:
        _say(client, token, text)  # now at the first skill question
    llm.handler = lambda text: AnswerReview(
        rating=3, vague=False, follow_up="", evidence="", concern=""
    )
    before = len(llm.calls)
    with admin_engine.connect() as conn, conn.begin():
        conn.execute(
            sql("SELECT id FROM prescreens WHERE token = :t FOR UPDATE"), {"t": token}
        )  # another answer in progress
        busy = _say(client, token, "8 years of Java on payment systems", expect=409)
    assert busy["detail"] == "Still reading your last answer. Try again in a moment."
    assert len(llm.calls) == before
    screen = _say(client, token, "8 years of Java on payment systems")
    assert len(llm.calls) == before + 1 and screen["answered"] == 7


def test_a_failed_link_task_lets_the_next_interested_reply_start_over(
    client, sent, admin_engine, monkeypatch
):
    # Audit L1: a failure cancels the screen instead of leaving it open without a link.
    def broken(data):
        raise RuntimeError("boom")

    from app.modules.prescreen import script

    working = script.build
    monkeypatch.setattr(script, "build", broken)
    owner, job, _, phone = _interested(client, sent, admin_engine)
    assert len(sent.sms_to(phone)) == 1
    (failed,) = _screens(client, owner, job["id"])
    assert failed["status"] == "cancelled" and failed["block_reason"] == "error"
    monkeypatch.setattr(script, "build", working)
    text_in(client, phone, "Yes, still interested", sid="SM-retry-1")
    assert [s["status"] for s in _screens(client, owner, job["id"])] == ["active", "cancelled"]
    assert len(sent.sms_to(phone)) == 2 and _token(sent, phone)
