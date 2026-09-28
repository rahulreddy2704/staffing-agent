"""The SendGrid Inbound Parse adapter: form fields in, InboundEmail out."""

import json
from datetime import UTC, datetime

from app.modules.integrations.inbound_email import html_to_text, parse_sendgrid, recipient_token

TOKEN = "0123456789abcdef0123456789abcdef"
FIELDS = {
    "from": '"Sam Recruiter" <Sam@Northstar.example>',
    "to": "Jobs Desk <jobs+0123456789abcdef0123456789abcdef@inbound.example>, cc@example.com",
    "subject": "  Fwd: Req 4471  ",
    "text": "Senior Java Developer",
    "headers": "Message-ID: <abc@mail.example>\nDate: Mon, 21 Sep 2026 09:14:00 -0500\nX-Other: 1",
    "envelope": json.dumps({"to": [f"JOBS+{TOKEN}@inbound.example"], "from": "sam@x"}),
    "SPF": "pass",
    "dkim": "{@northstar.example : pass}",
    "attachment-info": '{"attachment1": {"filename": "JD Final.pdf", "type": "application/pdf"}}',
}


def test_fields_are_parsed():
    email = parse_sendgrid(FIELDS, {"attachment1": ("attachment1", "", b"%PDF-1.4")})
    assert email.message_id == "<abc@mail.example>"
    assert (email.from_name, email.from_email) == ("Sam Recruiter", "sam@northstar.example")
    assert email.recipients[0] == f"jobs+{TOKEN}@inbound.example"  # the envelope comes first
    assert "cc@example.com" in email.recipients
    assert email.subject == "Fwd: Req 4471"
    assert email.sent_at == datetime(2026, 9, 21, 14, 14, tzinfo=UTC)
    assert (email.spf, email.dkim) == ("pass", "{@northstar.example : pass}")
    assert [(a.filename, a.content_type) for a in email.attachments] == [
        ("JD Final.pdf", "application/pdf")
    ]
    assert "headers" in email.raw_fields and "attachment-info" not in email.raw_fields


def test_missing_or_broken_fields_are_tolerated():
    email = parse_sendgrid(
        {"text": "", "html": "<p>Hi</p>", "envelope": "not json", "headers": "Date: garbage"}, {}
    )
    assert email.message_id is None and email.sent_at is None
    assert email.from_email is None and email.recipients == []
    assert email.text == "Hi"


def test_the_agency_token_comes_from_the_right_recipient():
    domain = "inbound.example"
    assert recipient_token([f"jobs+{TOKEN}@inbound.example"], domain) == TOKEN
    assert (
        recipient_token(["cc@example.com", f"JOBS+{TOKEN.upper()}@INBOUND.EXAMPLE"], domain)
        == TOKEN
    )
    assert recipient_token([f"jobs+{TOKEN}@other.example"], domain) is None
    assert recipient_token([f"sales+{TOKEN}@inbound.example"], domain) is None
    assert recipient_token(["jobs+short@inbound.example"], domain) is None


def test_html_to_text_keeps_structure_and_drops_scripts():
    text = html_to_text(
        "<html><head><title>x</title></head><body><h1>Java Dev</h1><p>Req&nbsp;1</p>"
        "<script>alert(1)</script><ul><li>Java</li><li>SQL</li></ul></body></html>"
    )
    assert [line for line in text.splitlines() if line.strip()] == [
        "Java Dev",
        "Req 1",
        "Java",
        "SQL",
    ]
