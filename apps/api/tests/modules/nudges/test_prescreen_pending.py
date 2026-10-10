"""Done-when (rule 1, second half): a pre-screen link nobody opens is sent again, and the
nudges stop as soon as the candidate starts it."""

import re
from datetime import timedelta

from tests.modules.nudges.helpers import nudge_messages, reply, run, steps, world
from tests.support import API

H = timedelta(hours=1)


def _link_sent(client, w, sent, clock):
    clock.now += timedelta(minutes=10)  # the reply comes after the outreach
    reply(client, w, "Yes I'm interested")  # an interested reply gets the pre-screen link
    assert len(sent.sms) == 2 and "/s/" in sent.sms[1].body


def test_an_unopened_link_is_sent_again_and_the_outreach_nudge_is_not(
    client, sent, clock, admin_engine
):
    w = world(client, admin_engine)
    _link_sent(client, w, sent, clock)
    assert not run(w.owner, clock, 20 * H)
    assert run(w.owner, clock, 5 * H) == {"fired": 1}
    nudge = sent.sms[-1]
    assert len(sent.sms) == 3 and nudge.to == w.phone
    token = re.search(r"/s/([0-9a-f]{32})", sent.sms[1].body).group(1)
    assert f"/s/{token}" in nudge.body and "5 minutes" in nudge.body
    # The candidate answered the outreach, so only the pre-screen reminder fired.
    assert [s["trigger"] for s in steps(admin_engine, w.owner)] == ["prescreen_pending"]
    assert len(nudge_messages(admin_engine, w.owner)) == 1


def test_starting_the_pre_screen_stops_the_reminders(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    _link_sent(client, w, sent, clock)
    run(w.owner, clock, 25 * H)
    token = re.search(r"/s/([0-9a-f]{32})", sent.sms[1].body).group(1)
    answered = client.post(f"{API}/screens/{token}/answers", json={"text": "Yes"})
    assert answered.status_code == 200, answered.text
    assert not run(w.owner, clock, 30 * H)
    assert len(sent.sms) == 3  # the first reminder only


def test_reminders_are_limited_to_the_rules_repeats(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    _link_sent(client, w, sent, clock)
    run(w.owner, clock, 25 * H)
    run(w.owner, clock, 25 * H)
    run(w.owner, clock, 25 * H)  # the ghosting flag, not a third reminder
    assert len(sent.sms) == 4
    reminders = [s for s in steps(admin_engine, w.owner) if s["trigger"] == "prescreen_pending"]
    assert [s["step"] for s in reminders] == [1, 2]
