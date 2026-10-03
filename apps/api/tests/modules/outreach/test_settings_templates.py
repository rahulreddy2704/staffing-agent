"""Templates, outreach settings, the dev reply simulator and tenant isolation."""

from tests.modules.outreach.helpers import (
    AGENCY_NUMBER,
    candidates,
    contact,
    matched_job,
    phone_of,
    ready,
    text_in,
)
from tests.support import API, actions, invite_and_accept, signup


def test_templates_are_managed_by_admins(client, sent, admin_engine):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    built_in = client.get(f"{API}/outreach/templates", headers=recruiter.headers).json()
    assert [(t["channel"], t["built_in"]) for t in built_in] == [("email", True), ("sms", True)]
    body = {"name": "Short", "channel": "sms", "body": "Hi {{first_name}}! {{job_title}}?"}
    assert (
        client.post(f"{API}/outreach/templates", json=body, headers=recruiter.headers).status_code
        == 403
    )
    bad = client.post(
        f"{API}/outreach/templates", json=body | {"body": "Hi {{name}}"}, headers=owner.headers
    )
    assert bad.status_code == 400 and "{{name}}" in bad.json()["detail"]
    made = client.post(
        f"{API}/outreach/templates", json=body | {"is_default": True}, headers=owner.headers
    )
    assert made.status_code == 201, made.text
    listing = client.get(f"{API}/outreach/templates?channel=sms", headers=owner.headers).json()
    assert [t["name"] for t in listing] == ["Short"]  # the built-in steps aside for a default

    ready(client, owner)
    candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    assert sent.sms[0].body.startswith("Acme Staffing: Hi Casey0! Senior Java Developer?")

    tid = made.json()["id"]
    updated = client.patch(
        f"{API}/outreach/templates/{tid}", json={"name": "Shorter"}, headers=owner.headers
    )
    assert updated.json()["name"] == "Shorter"
    assert (
        client.delete(f"{API}/outreach/templates/{tid}", headers=owner.headers).status_code == 204
    )
    assert "message_template.archived" in actions(admin_engine, owner.agency_id)


def test_preview_fills_sample_values(client):
    owner = signup(client)
    body = {
        "channel": "sms",
        "body": "Hi {{first_name}}, {{job_title}} at {{rate}}. {{personal_note}}",
    }
    preview = client.post(
        f"{API}/outreach/templates/preview", json=body, headers=owner.headers
    ).json()
    assert preview["problems"] == []
    assert preview["body"].startswith("Acme Staffing: Hi Jordan, Senior Java Developer at $70/hr.")
    assert preview["body"].endswith("Reply STOP to opt out.")


def test_settings_validate_and_numbers_belong_to_one_agency(client):
    owner, other = signup(client), signup(client, agency_name="Other Staffing")
    view = client.get(f"{API}/outreach/settings", headers=owner.headers).json()
    assert view["sms_ready"] is False and view["quiet_start_hour"] == 8 and view["daily_limit"] == 2
    saved = ready(client, owner, sms_number="(512) 555-0100", weekly_limit=6)
    assert saved["sms_number"] == AGENCY_NUMBER and saved["email_ready"] is True
    bad = client.patch(
        f"{API}/outreach/settings", json={"sms_number": "+44 20 7946 0000"}, headers=owner.headers
    )
    assert bad.status_code == 400
    limits = client.patch(
        f"{API}/outreach/settings",
        json={"daily_limit": 5, "weekly_limit": 3},
        headers=owner.headers,
    )
    assert limits.status_code == 400
    taken = client.patch(
        f"{API}/outreach/settings", json={"sms_number": AGENCY_NUMBER}, headers=other.headers
    )
    assert taken.status_code == 409
    recruiter = invite_and_accept(client, owner)
    assert (
        client.patch(f"{API}/outreach/settings", json={}, headers=recruiter.headers).status_code
        == 403
    )


def test_the_dev_simulator_and_tenant_isolation(client, sent, admin_engine):
    owner, other = signup(client), signup(client, agency_name="Other Staffing")
    ready(client, owner)
    (candidate_id,) = candidates(owner, 1)
    job = matched_job(client, owner)
    contact(client, owner, job["id"])
    phone = phone_of(admin_engine, candidate_id)
    simulated = client.post(
        f"{API}/outreach/dev/inbound-sms",
        json={"from_number": phone, "body": "Sounds good"},
        headers=owner.headers,
    )
    assert simulated.status_code == 204
    threads = client.get(f"{API}/candidates/{candidate_id}/threads", headers=owner.headers).json()
    assert threads[0]["last_label"] == "interested"
    # The pre-screen link (C5) answered it.
    assert threads[0]["preview"].startswith("Thanks, Casey0! Next step")

    # Agency B sees none of it, and a text to A's number never lands in B.
    text_in(client, phone, "Another one", sid="SM-iso")
    assert client.get(f"{API}/inbox/threads", headers=other.headers).json()["total"] == 0
    thread_id = threads[0]["id"]
    assert client.get(f"{API}/inbox/threads/{thread_id}", headers=other.headers).status_code == 404
    assert client.get(f"{API}/jobs/{job['id']}/outreach", headers=other.headers).status_code == 404
    reply = client.post(
        f"{API}/inbox/threads/{thread_id}/messages", json={"body": "hi"}, headers=other.headers
    )
    assert reply.status_code == 404
    assert client.get(f"{API}/outreach/templates", headers=other.headers).status_code == 200


def test_texting_hours_can_not_be_widened_past_8_am_to_8_pm(client):
    owner = signup(client)
    for body in ({"quiet_start_hour": 6}, {"quiet_start_hour": 7}, {"quiet_end_hour": 21}):
        response = client.patch(f"{API}/outreach/settings", json=body, headers=owner.headers)
        assert response.status_code in (400, 422), body
    narrowed = client.patch(
        f"{API}/outreach/settings",
        json={"quiet_start_hour": 9, "quiet_end_hour": 18},
        headers=owner.headers,
    )
    assert narrowed.status_code == 200 and narrowed.json()["quiet_end_hour"] == 18


def test_a_subject_can_not_carry_a_line_break(client):
    owner = signup(client)
    ready(client, owner)
    body = {"channel": "email", "subject": "Hi\r\nBcc: x@example.com", "body": "Hello"}
    response = client.post(f"{API}/outreach/templates/preview", json=body, headers=owner.headers)
    assert response.status_code in (400, 422)
