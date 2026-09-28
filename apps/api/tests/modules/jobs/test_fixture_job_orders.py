"""The 20 fixture job orders (tests/fixtures/jobs) through the real intake paths: the paste
endpoint for the .txt files, the webhook (with the PDF/DOCX attachment) for the emails.

The LLM answers with each fixture's ground truth, so these tests check the plumbing and that
grounding keeps every correct value after text extraction; the parse quality itself is
measured with real Claude calls by scripts/eval_job_parsing.py.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.modules.jobs.parsing import JobLocation, JobRates, ParsedJobOrder
from tests.modules.jobs.helpers import WEBHOOK_SECRET, get_job, intake_address, post_email
from tests.support import API, signup

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "jobs"
TRUTH = json.loads((FIXTURES / "ground_truth.json").read_text(encoding="utf-8"))
_AUTH_LINE = re.compile(
    r"^.*(authoriz|sponsor|citizen|green card|\bgc\b|\bead\b|h-?1b|\btn\b|\bopt\b|\bcpt\b|usc).*$",
    re.I | re.M,
)


def truth_parse(truth: dict[str, Any], text: str) -> ParsedJobOrder:
    statement = _AUTH_LINE.search(text) if truth["work_auth_allowed"] else None
    return ParsedJobOrder(
        title=truth["title"],
        client_name=truth["client_name"],
        must_have_skills=truth["must_have_skills"],
        nice_to_have_skills=truth["nice_to_have_skills"],
        min_years_experience=truth["min_years_experience"],
        location=JobLocation(
            city=truth["city"], state=truth["state"], country="US" if truth["city"] else None
        ),
        remote_type=truth["remote_type"],
        employment_type=truth["employment_type"],
        duration=None,
        start_date=None,
        openings=truth["openings"],
        rates=JobRates(
            bill_rate=truth["bill_rate"],
            pay_rate_min=truth["pay_rate_min"],
            pay_rate_max=truth["pay_rate_max"],
            rate_unit=truth["rate_unit"],
        ),
        work_authorization_allowed=truth["work_auth_allowed"] if statement else [],
        work_authorization_statement=statement.group(0).strip() if statement else None,
        c2c_allowed=truth["c2c_allowed"],
        interview_process=None,
    )


@pytest.fixture(autouse=True)
def webhook(configure):
    # The fixture emails are addressed to jobs+<TOKEN>@inbound.staffpilot.test.
    configure(inbound_webhook_secret=WEBHOOK_SECRET, inbound_email_domain="inbound.staffpilot.test")


@pytest.fixture
def owner(client, llm):
    def handler(text: str) -> ParsedJobOrder:
        truth = next(t for t in TRUTH if t["title"].lower() in text.lower())
        return truth_parse(truth, text)

    llm.handler = handler
    return signup(client)


def submit(client, owner, truth) -> str:
    """Send one fixture through its intake path; returns the new job's id."""
    path = FIXTURES / truth["file"]
    if truth["kind"] == "paste":
        response = client.post(
            f"{API}/jobs/intake/paste",
            json={"text": path.read_text(encoding="utf-8")},
            headers=owner.headers,
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]
    token = intake_address(client, owner).split("+")[1].split("@")[0]
    email = json.loads(path.read_text(encoding="utf-8").replace("<TOKEN>", token))
    attachment = email.pop("_attachment_file", None)
    files = None
    if attachment:
        info = json.loads(email["attachment-info"])["attachment1"]
        files = [
            ("attachment1", (info["filename"], (FIXTURES / attachment).read_bytes(), info["type"]))
        ]
    response = post_email(client, email, files=files)
    assert response.json() == {"status": "created"}, (truth["file"], response.text)
    jobs = client.get(f"{API}/jobs", params={"sort": "updated", "limit": 1}, headers=owner.headers)
    return jobs.json()["items"][0]["id"]


@pytest.mark.parametrize("truth", TRUTH, ids=[t["file"] for t in TRUTH])
def test_every_fixture_becomes_a_draft_with_its_requirements(client, owner, truth):
    detail = get_job(client, owner, submit(client, owner, truth))
    assert detail["parse_status"] == "parsed", detail["parse_error"]
    assert detail["source"] == ("paste" if truth["kind"] == "paste" else "email")
    assert detail["title"] == truth["title"]
    assert detail["must_have_skills"] == truth["must_have_skills"]
    assert detail["nice_to_have_skills"] == truth["nice_to_have_skills"]
    assert detail["remote_type"] == truth["remote_type"]
    assert detail["work_auth_allowed"] == sorted(truth["work_auth_allowed"])
    for rate in ("bill_rate", "pay_rate_min", "pay_rate_max"):
        expected = truth[rate]
        assert (float(detail[rate]) if detail[rate] else None) == (
            float(expected) if expected else None
        ), rate
