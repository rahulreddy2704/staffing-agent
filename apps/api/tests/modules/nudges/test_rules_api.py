"""The rules: created with defaults on first read, edited by owners and admins (read by
recruiters), validated, and previewed."""

from datetime import timedelta

from tests.modules.nudges.helpers import rules, run, set_rule, world
from tests.support import API, actions, invite_and_accept, signup

TRIGGERS = [
    "outreach_no_reply",
    "prescreen_pending",
    "start_confirm",
    "start_checkin",
    "client_followup",
    "ghosting_risk",
]


def test_the_first_read_creates_the_default_rules_once(client, admin_engine):
    owner = signup(client)
    found = rules(client, owner)
    assert list(found) == TRIGGERS
    assert all(rule["enabled"] for rule in found.values())
    first = found["outreach_no_reply"]
    assert (first["delay_hours"], first["max_repeats"], first["repeat_hours"]) == (24, 2, 24)
    assert first["channel"] == "auto" and first["sends_messages"] is True
    assert "{{recruiter_name}}" in first["body"] and "Following up" in first["subject"]
    assert found["start_confirm"]["delay_hours"] == 48  # two days before
    assert found["start_checkin"]["delay_hours"] == 0  # the start day
    assert found["client_followup"]["delay_hours"] == 48
    assert (
        found["client_followup"]["sends_messages"] is False
        and found["client_followup"]["body"] is None
    )
    assert "start_date" in found["start_confirm"]["variables"]
    assert "screening_link" in found["prescreen_pending"]["variables"]
    assert "start_date" not in first["variables"] and "personal_note" not in first["variables"]

    again = rules(client, owner)
    assert {k: v["id"] for k, v in again.items()} == {k: v["id"] for k, v in found.items()}
    assert actions(admin_engine, owner.agency_id).count("nudge_rule.created") == 6


def test_owners_and_admins_edit_recruiters_read(client, admin_engine):
    owner = signup(client)
    riley = invite_and_accept(client, owner)
    assert len(rules(client, riley)) == 6
    rule = rules(client, owner)["outreach_no_reply"]
    refused = client.patch(
        f"{API}/nudges/rules/{rule['id']}", json={"enabled": False}, headers=riley.headers
    )
    assert refused.status_code == 403

    edited = set_rule(
        client, owner, "outreach_no_reply", delay_hours=36, max_repeats=3, repeat_hours=12,
        channel="sms", enabled=False,
    )  # fmt: skip
    assert (edited["delay_hours"], edited["max_repeats"], edited["repeat_hours"]) == (36, 3, 12)
    assert edited["channel"] == "sms" and edited["enabled"] is False
    assert rules(client, riley)["outreach_no_reply"]["delay_hours"] == 36
    assert "nudge_rule.updated" in actions(admin_engine, owner.agency_id)


def test_edits_are_validated(client):
    owner = signup(client)
    rules(client, owner)
    bad = {
        "start_confirm": {"delay_hours": 400},  # at most two weeks
        "client_followup": {"max_repeats": 6},
        "start_checkin": {"max_repeats": 2},  # the check-in goes once
        "outreach_no_reply": {"body": "Hi {{nickname}}"},
    }
    for trigger, fields in bad.items():
        assert set_rule(
            client, owner, trigger, expect=400 if trigger != "client_followup" else 422, **fields
        )
    long_text = set_rule(client, owner, "outreach_no_reply", expect=400, body="x" * 481)
    assert "480" in long_text["detail"]
    assert (
        "personal_note"
        in set_rule(client, owner, "outreach_no_reply", expect=400, body="Hi {{personal_note}}")[
            "detail"
        ]
    )
    assert (
        "start_date"
        in set_rule(client, owner, "outreach_no_reply", expect=400, body="Starts {{start_date}}")[
            "detail"
        ]
    )
    set_rule(client, owner, "outreach_no_reply", expect=400, channel="email", subject="")
    assert (
        set_rule(client, owner, "client_followup", body="ignored", channel="sms")["body"] is None
    )  # recruiter rules have no message


def test_the_preview_shows_the_message_with_sample_values(client):
    owner = signup(client)
    shown = client.post(
        f"{API}/nudges/rules/preview",
        json={
            "trigger": "start_confirm",
            "subject": "Start: {{job_title}}",
            "body": "Hi {{first_name}}, you start {{start_date}} with {{agency_name}}.",
        },
        headers=owner.headers,
    ).json()
    assert shown["problems"] == []
    assert shown["text"]["body"] == "Hi Jordan, you start Monday, Oct 12 with Acme Staffing."
    assert shown["email"]["subject"] == "Start: Senior Java Developer"
    wrong = client.post(
        f"{API}/nudges/rules/preview",
        json={"trigger": "outreach_no_reply", "body": "Hi {{first_name}} {{start_date}}"},
        headers=owner.headers,
    ).json()
    assert wrong["problems"] and "start_date" in wrong["problems"][0]


def test_a_rule_edit_reaches_the_next_run(client, sent, clock, admin_engine):
    w = world(client, admin_engine)
    set_rule(client, w.owner, "outreach_no_reply", channel="email", subject="Re: {{job_title}}")
    run(w.owner, clock, timedelta(hours=25))
    # Email needs the agency's postal address (set up) and the candidate's address.
    assert sent.sms[1:] == [] and len(sent.email) == 1
    assert sent.email[0].subject == "Re: Senior Java Developer"
