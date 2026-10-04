"""CSV bulk import from any ATS export: preview, column mapping, run, merge rules."""

import pytest

from app.modules.candidates import csv_mapping
from tests.modules.candidates.helpers import (
    list_candidates,
    parsed_resume,
    upload_csv,
    upload_people,
)
from tests.support import API, actions, activity_rows, signup

BULLHORN_EXPORT = (
    "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills,Visa Status,Status,Source,"
    "Last Contacted,Email Opt Out,SMS Opt In\n"
    "Maria,Garcia,maria.garcia@example.com,(214) 555-0101,Registered Nurse,Dallas,Texas,"
    '"BLS, ACLS, Epic",US Citizen,Active,Indeed,03/15/2026,No,Yes\n'
    "Wei,Zhang,wei.zhang@example.com,214.555.0102,Data Engineer,Plano,TX,"
    "Python; Spark; Airflow,H-1B,Placed,LinkedIn,,Yes,No\n"
    "Maria,Garcia,MARIA.GARCIA@example.com,,Charge Nurse,Dallas,TX,Telemetry,,,,,,\n"
    ",,nobody@example.com,,,,,,,,,,,\n"
)


@pytest.fixture
def owner(client):
    return signup(client)


def preview(client, owner, content=BULLHORN_EXPORT):
    response = upload_csv(client, owner, content)
    assert response.status_code == 201, response.text
    return response.json()


def start(client, owner, import_id, mapping, attested=False):
    response = client.post(
        f"{API}/candidate-imports/{import_id}/start",
        json={"mapping": mapping, "sms_consent_attested": attested},
        headers=owner.headers,
    )
    return response


def test_the_preview_suggests_a_mapping_from_the_headers(client, owner):
    body = preview(client, owner)
    assert (body["kind"], body["status"], body["total"]) == ("csv", "pending_mapping", 4)
    assert body["preview"]["headers"][:3] == ["First Name", "Last Name", "Email"]
    assert body["preview"]["sample_rows"][0][:2] == ["Maria", "Garcia"]
    assert body["preview"]["suggested_mapping"] == {
        "First Name": "first_name",
        "Last Name": "last_name",
        "Email": "email",
        "Mobile Phone": "phone",
        "Title": "title",
        "City": "city",
        "State": "state",
        "Skills": "skills",
        "Visa Status": "work_authorization",
        "Status": "status",
        "Source": "source_detail",
        "Last Contacted": "last_contacted_at",
        "Email Opt Out": "email_opt_out",
        "SMS Opt In": "sms_opt_in",
    }
    assert {f["field"] for f in body["fields"]} == set(csv_mapping.CSV_FIELDS)


def test_an_import_creates_and_merges_candidates_and_reports_row_errors(
    client, owner, admin_engine
):
    body = preview(client, owner)
    mapping = body["preview"]["suggested_mapping"]
    response = start(client, owner, body["id"], mapping, attested=True)
    assert response.status_code == 200, response.text

    result = client.get(f"{API}/candidate-imports/{body['id']}", headers=owner.headers).json()
    assert result["status"] == "completed"
    # Row 4 is Maria again (email differs only in case): merged, not created twice.
    assert (result["created"], result["merged"], result["skipped"], result["failed"]) == (
        2,
        1,
        0,
        1,
    )
    assert result["row_errors"] == [{"row": 5, "message": "Missing the candidate's name."}]

    listing = list_candidates(client, owner, sort="name")
    assert [c["full_name"] for c in listing["items"]] == ["Maria Garcia", "Wei Zhang"]
    maria_id = listing["items"][0]["id"]
    maria = client.get(f"{API}/candidates/{maria_id}", headers=owner.headers).json()
    assert maria["title"] == "Registered Nurse"  # a CSV only fills blanks
    assert maria["skills"] == ["BLS", "ACLS", "Epic", "Telemetry"]
    assert (maria["state"], maria["work_authorization"], maria["source_detail"]) == (
        "TX",
        "us_citizen",
        "Indeed",
    )
    assert maria["last_contacted_at"].startswith("2026-03-15")
    assert (maria["sms_opt_in"], maria["email_opt_out"], maria["source"]) == (
        True,
        False,
        "csv_import",
    )
    assert maria["sms_consent_source"] == "csv_import" and maria["sms_consent_at"]
    wei = client.get(f"{API}/candidates/{listing['items'][1]['id']}", headers=owner.headers).json()
    assert (wei["status"], wei["email_opt_out"], wei["skills"]) == (
        "placed",
        True,
        ["Python", "Spark", "Airflow"],
    )
    logged = actions(admin_engine, owner.agency_id)
    assert logged.count("candidate.created") == 2
    assert logged.count("candidate.merged") == 1
    assert {"import.created", "import.started", "import.completed"} <= set(logged)


def test_sms_opt_in_is_ignored_without_the_consent_attestation(client, owner, admin_engine):
    body = preview(client, owner)
    assert start(client, owner, body["id"], body["preview"]["suggested_mapping"]).status_code == 200
    result = client.get(f"{API}/candidate-imports/{body['id']}", headers=owner.headers).json()
    assert "sms_opt_in" not in result["column_mapping"].values()
    listing = list_candidates(client, owner, sort="name")
    maria = client.get(f"{API}/candidates/{listing['items'][0]['id']}", headers=owner.headers)
    assert (maria.json()["sms_opt_in"], maria.json()["sms_consent_source"]) == (False, None)
    started = [
        r for r in activity_rows(admin_engine, owner.agency_id) if r["action"] == "import.started"
    ]
    assert started[0]["metadata"]["sms_consent_attested"] is False


def test_rows_matching_existing_candidates_only_fill_blanks_and_apply_safety_fields(
    client, owner, llm
):
    upload_people(client, owner, llm, parsed_resume("Jane Doe"))
    csv = (
        "Name,Email,Title,Availability,Status,Email Opt Out,SMS Opt In\n"
        "Jane Doe,jane@example.com,Janitor,2 weeks,Do Not Use,yes,yes\n"
    )
    body = preview(client, owner, csv)
    start(client, owner, body["id"], body["preview"]["suggested_mapping"])

    jane = list_candidates(client, owner)["items"][0]
    detail = client.get(f"{API}/candidates/{jane['id']}", headers=owner.headers).json()
    assert detail["title"] == "Senior Software Engineer"  # not overwritten
    assert detail["availability"] == "2 weeks"  # blank, so filled
    assert detail["status"] == "do_not_use"  # the cautious value always wins
    assert detail["email_opt_out"] is True
    assert detail["sms_opt_in"] is False  # a merge never grants SMS consent


def test_an_identical_row_is_skipped(client, owner):
    csv = "Name,Email\nJane Doe,jane@example.com\n"
    first = preview(client, owner, csv)
    start(client, owner, first["id"], first["preview"]["suggested_mapping"])
    second = preview(client, owner, csv)
    start(client, owner, second["id"], second["preview"]["suggested_mapping"])
    result = client.get(f"{API}/candidate-imports/{second['id']}", headers=owner.headers).json()
    assert (result["created"], result["merged"], result["skipped"]) == (0, 0, 1)
    assert list_candidates(client, owner)["total"] == 1


@pytest.mark.parametrize(
    "mapping,message",
    [
        ({"Email": "email"}, "name"),
        ({"First Name": "full_name", "Last Name": "full_name"}, "Only one column"),
        ({"Nope": "email", "First Name": "full_name"}, "Unknown column"),
        ({"First Name": "salary"}, "Unknown field"),
    ],
)
def test_invalid_mappings_are_refused(client, owner, mapping, message):
    body = preview(client, owner)
    response = start(client, owner, body["id"], mapping)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_an_import_can_only_start_once(client, owner):
    body = preview(client, owner)
    start(client, owner, body["id"], body["preview"]["suggested_mapping"])
    again = start(client, owner, body["id"], body["preview"]["suggested_mapping"])
    assert again.status_code == 409


@pytest.mark.parametrize(
    "content,message",
    [
        ("", "empty"),
        ("Name,Email\n", "at least one candidate"),
        ("PK\x03\x04 excel bytes", "Excel"),
    ],
)
def test_unusable_files_are_refused(client, owner, content, message):
    response = upload_csv(client, owner, content)
    assert response.status_code == 400
    assert message in response.json()["detail"]


def test_too_many_rows_are_refused(client, owner, monkeypatch):
    monkeypatch.setattr("app.modules.candidates.imports.MAX_CSV_ROWS", 2)
    response = upload_csv(client, owner, "Name\nA B\nC D\nE F\n")
    assert response.status_code == 400
    assert "more than 2 rows" in response.json()["detail"]


def test_semicolon_files_and_windows_encodings_are_read(client, owner):
    content = "Nom;Prénom;Courriel\nDubois;Chloé;chloe@example.com\n".encode("cp1252")
    response = client.post(
        f"{API}/candidate-imports/csv",
        files=[("file", ("export.csv", content, "text/csv"))],
        headers=owner.headers,
    )
    body = response.json()
    assert body["preview"]["headers"] == ["Nom", "Prénom", "Courriel"]
    mapping = {"Nom": "last_name", "Prénom": "first_name", "Courriel": "email"}
    start(client, owner, body["id"], mapping)
    assert list_candidates(client, owner)["items"][0]["full_name"] == "Chloé Dubois"


def test_imports_are_listed_newest_first(client, owner):
    first = preview(client, owner)
    second = preview(client, owner, "Name\nJane Doe\n")
    items = client.get(f"{API}/candidate-imports", headers=owner.headers).json()["items"]
    assert [i["id"] for i in items] == [second["id"], first["id"]]
    assert items[0]["created_by"]["id"] == owner.user_id


def test_suggest_mapping_prefers_first_and_last_name_over_a_full_name_column():
    mapping = csv_mapping.suggest_mapping(["Name", "First Name", "Last Name", "E-mail 2", "Cell"])
    assert mapping == {
        "Name": None,
        "First Name": "first_name",
        "Last Name": "last_name",
        "E-mail 2": "email",
        "Cell": "phone",
    }
