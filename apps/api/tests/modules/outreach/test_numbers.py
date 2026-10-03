"""The agency's texting number: Twilio must own it, an old number still routes replies (and
STOPs) to the agency, and a number never moves to another agency."""

from app.modules.integrations.sms_sender import SmsDeliveryError
from tests.modules.outreach.helpers import (
    AGENCY_NUMBER,
    candidates,
    contact,
    matched_job,
    phone_of,
    ready,
    rows,
    text_in,
)
from tests.support import API, signup

NEW_NUMBER = "+15125550199"


def _set_number(client, account, number, expect=200):
    response = client.patch(
        f"{API}/outreach/settings", json={"sms_number": number}, headers=account.headers
    )
    assert response.status_code == expect, response.text
    return response.json()


def test_a_stop_to_the_old_number_still_works_after_a_change(client, sent, admin_engine):
    owner = signup(client)
    ready(client, owner)
    (cid,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"], personalize=False)
    phone = phone_of(admin_engine, cid)

    assert _set_number(client, owner, NEW_NUMBER)["sms_number"] == NEW_NUMBER
    reply = text_in(client, phone, "STOP", sid="SM-old-number", to=AGENCY_NUMBER)

    assert reply.status_code == 200
    blocked = rows(admin_engine, "SELECT address FROM contact_suppressions")
    assert blocked == [{"address": phone}]
    history = rows(
        admin_engine,
        "SELECT number, released_at IS NOT NULL AS released FROM agency_sms_numbers"
        " ORDER BY number",
    )
    assert history == [
        {"number": AGENCY_NUMBER, "released": True},
        {"number": NEW_NUMBER, "released": False},
    ]


def test_a_number_another_agency_used_cant_be_claimed(client, sent):
    first = signup(client)
    ready(client, first)
    _set_number(client, first, NEW_NUMBER)  # AGENCY_NUMBER is now first's old number

    second = signup(client, agency_name="Rival Recruiting")
    taken = _set_number(client, second, AGENCY_NUMBER, expect=409)

    assert taken["detail"] == "That number is already used by another agency."


def test_twilio_must_own_the_number(client, sent, monkeypatch):
    owner = signup(client)

    class NotOurs:
        def owns_number(self, number):
            return False

    monkeypatch.setattr("app.modules.outreach.service.get_sms_sender", lambda: NotOurs())
    refused = _set_number(client, owner, AGENCY_NUMBER, expect=400)
    assert "isn't on StaffPilot's Twilio account" in refused["detail"]

    class Down:
        def owns_number(self, number):
            raise SmsDeliveryError("Twilio returned 503")

    monkeypatch.setattr("app.modules.outreach.service.get_sms_sender", lambda: Down())
    unchecked = _set_number(client, owner, AGENCY_NUMBER, expect=400)
    assert unchecked["detail"] == "Couldn't check the number with Twilio. Try again."
