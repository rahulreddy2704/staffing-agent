"""Source settings through the API: create, edit, secrets, permissions, connection tests,
raw postings, and agency isolation."""

from sqlalchemy import text

from tests.modules.sources import vendor_emails
from tests.modules.sources.helpers import (
    MAILBOX,
    create_source,
    dice_source,
    email_source,
    get_source,
    postings,
    run_now,
)
from tests.support import API, actions, invite_and_accept, signup


def test_creating_a_source_validates_and_hides_the_secret(client, admin_engine):
    owner = signup(client)
    source = create_source(client, owner, email_source())
    assert source["config"] == {
        "host": "imap.gmail.com",
        "port": 993,
        "username": MAILBOX,
        "folder": "INBOX",
        "initial_days": 3,
        "max_messages": 200,
    }
    assert source["has_secret"] is True and "secret" not in source
    assert source["enabled"] is True and source["next_run_at"] is not None
    assert source["posting_count"] == 0 and source["last_run"] is None
    with admin_engine.begin() as conn:
        stored = conn.execute(text("SELECT secret_encrypted FROM sources")).scalar()
    assert b"app-password" not in stored
    assert "source.created" in actions(admin_engine, owner.agency_id)


def test_bad_settings_are_refused_with_the_field_named(client):
    owner = signup(client)
    for body, message in [
        (email_source(config={"host": "imap.gmail.com"}), "username"),
        (email_source(config={"username": MAILBOX, "port": 0}), "port"),
        (email_source(config={"username": MAILBOX, "password": "x"}), "password"),
        (dice_source(config={"keywords": []}), "at least one search"),
        (dice_source(provider="theirstack"), "can't use"),
        (email_source(secret=None), "app password"),
    ]:
        response = client.post(f"{API}/sources", json=body, headers=owner.headers)
        assert response.status_code == 400, (body, response.text)
        assert message in response.json()["detail"], response.json()
    bad_schedule = client.post(
        f"{API}/sources", json=email_source(schedule_minutes=5), headers=owner.headers
    )
    assert bad_schedule.status_code == 422


def test_names_are_unique_per_agency(client):
    owner = signup(client)
    create_source(client, owner, email_source())
    again = client.post(f"{API}/sources", json=email_source(), headers=owner.headers)
    assert again.status_code == 409
    other = signup(client, agency_name="Other Agency")
    create_source(client, other, email_source())


def test_editing_a_source(client, admin_engine):
    owner = signup(client)
    source = create_source(client, owner, email_source())
    execute = admin_engine.begin
    with execute() as conn:
        conn.execute(text("UPDATE sources SET cursor = '{\"last_uid\": 9}'"))
    response = client.patch(
        f"{API}/sources/{source['id']}",
        json={
            "name": "Reqs inbox",
            "config": {"username": MAILBOX, "folder": "Requirements"},
            "schedule_minutes": 60,
            "secret": "new-app-password",
        },
        headers=owner.headers,
    )
    assert response.status_code == 200, response.text
    edited = response.json()
    assert edited["name"] == "Reqs inbox" and edited["config"]["folder"] == "Requirements"
    assert edited["schedule_minutes"] == 60
    with execute() as conn:
        cursor = conn.execute(text("SELECT cursor FROM sources")).scalar()
        meta = conn.execute(
            text("SELECT metadata FROM activities WHERE action = 'source.updated'")
        ).scalar()
    assert cursor == {}  # another folder: the old UIDs mean nothing there
    assert meta["fields"] == ["name", "config", "secret", "schedule_minutes"]
    assert "new-app-password" not in str(meta)


def test_turning_a_source_off_and_on(client):
    owner = signup(client)
    source = create_source(client, owner, email_source(enabled=False, secret=None))
    assert source["next_run_at"] is None
    refused = client.patch(
        f"{API}/sources/{source['id']}", json={"enabled": True}, headers=owner.headers
    )
    assert refused.status_code == 400 and "app password" in refused.json()["detail"]
    on = client.patch(
        f"{API}/sources/{source['id']}",
        json={"enabled": True, "secret": "app-password"},
        headers=owner.headers,
    )
    assert on.status_code == 200 and on.json()["enabled"] is True
    assert on.json()["next_run_at"] is not None


def test_an_unchanged_edit_writes_nothing(client, admin_engine):
    owner = signup(client)
    source = create_source(client, owner, email_source())
    response = client.patch(
        f"{API}/sources/{source['id']}", json={"name": "Vendor inbox"}, headers=owner.headers
    )
    assert response.status_code == 200
    assert "source.updated" not in actions(admin_engine, owner.agency_id)


def test_recruiters_can_view_and_run_but_only_admins_configure(client, providers):
    owner = signup(client)
    recruiter = invite_and_accept(client, owner)
    source = create_source(client, owner, email_source())
    path = f"{API}/sources/{source['id']}"
    for method, url, body in [
        ("POST", f"{API}/sources", dice_source()),
        ("PATCH", path, {"name": "x"}),
        ("DELETE", path, None),
        ("POST", f"{path}/test", None),
    ]:
        response = client.request(method, url, json=body, headers=recruiter.headers)
        assert response.status_code == 403, (method, url)
    assert client.get(f"{API}/sources", headers=recruiter.headers).status_code == 200
    assert client.get(f"{path}/runs", headers=recruiter.headers).status_code == 200
    run_now(client, recruiter, source["id"])
    [run] = client.get(f"{path}/runs", headers=recruiter.headers).json()["items"]
    assert run["trigger"] == "manual"


def test_testing_the_connection(client, providers):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    response = client.post(f"{API}/sources/{source['id']}/test", headers=owner.headers)
    assert response.json() == {
        "ok": True,
        "message": f"Connected to INBOX: {len(vendor_emails.CASES)} messages.",
    }
    client.patch(f"{API}/sources/{source['id']}", json={"secret": "wrong"}, headers=owner.headers)
    failed = client.post(f"{API}/sources/{source['id']}/test", headers=owner.headers).json()
    assert failed["ok"] is False and "rejected" in failed["message"]


def test_a_source_with_postings_is_turned_off_not_deleted(client, providers, admin_engine):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    empty = create_source(client, owner, email_source(name="Empty", enabled=False, secret=None))
    used = create_source(client, owner, email_source())
    run_now(client, owner, used["id"])
    assert client.delete(f"{API}/sources/{used['id']}", headers=owner.headers).status_code == 409
    assert client.delete(f"{API}/sources/{empty['id']}", headers=owner.headers).status_code == 204
    assert client.get(f"{API}/sources/{empty['id']}", headers=owner.headers).status_code == 404
    assert "source.deleted" in actions(admin_engine, owner.agency_id)


def test_the_list_shows_counts_and_the_last_run(client, providers):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    [listed] = client.get(f"{API}/sources", headers=owner.headers).json()["items"]
    assert listed["posting_count"] == vendor_emails.expected_postings()
    assert listed["last_run"]["status"] == "succeeded"
    assert listed["last_status"] == "succeeded" and listed["last_success_at"]


def test_the_catalog_describes_each_adapter_form(client):
    owner = signup(client)
    catalog = client.get(f"{API}/sources/catalog", headers=owner.headers).json()["adapters"]
    pairs = {(item["adapter"], item["provider"]) for item in catalog}
    assert pairs == {
        ("email_inbox", "imap"),
        ("dice", "apify"),
        ("indeed", "theirstack"),
        ("linkedin", "theirstack"),
        ("public_site", "scrapling"),
    }
    email = next(item for item in catalog if item["adapter"] == "email_inbox")
    fields = {field["name"]: field for field in email["fields"]}
    assert fields["username"]["required"] is True and fields["username"]["kind"] == "text"
    assert fields["port"] == fields["port"] | {"kind": "number", "default": 993, "maximum": 65535}
    assert email["secret_label"] == "App password"
    dice = next(item for item in catalog if item["adapter"] == "dice")
    kinds = {field["name"]: field["kind"] for field in dice["fields"]}
    assert kinds["keywords"] == "list" and kinds["third_party_only"] == "boolean"


def test_raw_postings_can_be_listed_filtered_and_opened(client, providers):
    owner = signup(client)
    providers.mailbox().load_fixtures()
    source = create_source(client, owner, email_source())
    run_now(client, owner, source["id"])
    oracle = postings(client, owner, q="oracle")
    assert [item["title"] for item in oracle["items"]] == ["Oracle DBA"]
    assert postings(client, owner, source_id=source["id"])["total"] > 1
    assert postings(client, owner, q="100%_")["total"] == 0
    page = postings(client, owner, limit=5, offset=5)
    assert len(page["items"]) == 5
    detail = client.get(
        f"{API}/raw-postings/{oracle['items'][0]['id']}", headers=owner.headers
    ).json()
    assert "Rate: $70/hr" in detail["body"]
    assert detail["raw"]["split_rule"] == "table"
    assert detail["external_id"].endswith("#2")


def test_another_agencys_sources_and_postings_are_404(client, providers):
    a = signup(client, agency_name="Agency A")
    b = signup(client, agency_name="Agency B")
    providers.mailbox().load_fixtures()
    source = create_source(client, b, email_source())
    run_now(client, b, source["id"])
    posting_id = postings(client, b)["items"][0]["id"]
    path = f"{API}/sources/{source['id']}"
    for method, url, body in [
        ("GET", path, None),
        ("PATCH", path, {"name": "hijacked"}),
        ("DELETE", path, None),
        ("POST", f"{path}/test", None),
        ("POST", f"{path}/run", None),
        ("GET", f"{path}/runs", None),
        ("GET", f"{API}/raw-postings/{posting_id}", None),
    ]:
        response = client.request(method, url, json=body, headers=a.headers)
        assert response.status_code == 404, (method, url, response.status_code)
    assert client.get(f"{API}/sources", headers=a.headers).json() == {"items": []}
    assert postings(client, a) == {"items": [], "total": 0}
    assert postings(client, a, source_id=source["id"])["total"] == 0
    assert get_source(client, b, source["id"])["name"] == "Vendor inbox"
