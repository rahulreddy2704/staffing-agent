"""The email inbox adapter: which messages a run reads, and the postings it makes of them."""

from datetime import UTC, datetime

import pytest

from app.modules.sources.adapters.base import SourceConfigError
from app.modules.sources.adapters.email_inbox import EmailInboxAdapter, EmailInboxConfig
from tests.modules.sources import vendor_emails
from tests.modules.sources.helpers import MAILBOX, FakeMailbox, Providers, _connect

NOW = datetime(2026, 9, 29, 12, 0, tzinfo=UTC)


def _adapter(
    box: FakeMailbox, cursor: dict | None = None, secret: str | None = "app-password", **config
) -> EmailInboxAdapter:
    providers = Providers(mailboxes={MAILBOX: box})
    settings = EmailInboxConfig(username=MAILBOX, **config)
    return EmailInboxAdapter(
        settings, secret, cursor or {}, connect=_connect(providers), now=lambda: NOW
    )


def _case(name: str) -> vendor_emails.Case:
    return next(case for case in vendor_emails.CASES if case.name == name)


def test_the_first_run_reads_the_last_few_days_and_remembers_the_last_uid():
    box = FakeMailbox(uidvalidity=7)
    box.load_fixtures()
    result = _adapter(box, initial_days=3).fetch(None)
    assert box.searches == ["since 2026-09-26"]
    assert result.cursor == {"uidvalidity": 7, "last_uid": len(vendor_emails.CASES)}
    assert len(result.postings) == vendor_emails.expected_postings()
    assert result.skipped == 3
    assert result.details["skipped"] == {"auto_reply": 1, "bounce": 1, "empty": 1}
    assert result.details["split_emails"] == sum(
        1 for case in vendor_emails.CASES if len(case.titles) > 1
    )


def test_later_runs_read_only_messages_after_the_cursor():
    box = FakeMailbox(uidvalidity=7)
    box.add(vendor_emails.build(_case("single_labelled"), 0))
    first = _adapter(box).fetch(None)
    box.add(vendor_emails.build(_case("fields_three"), 1))
    second = _adapter(box, first.cursor).fetch(NOW)
    assert box.searches[-1] == "after 1"
    assert [p.title for p in second.postings] == _case("fields_three").titles
    assert second.cursor["last_uid"] == 2


def test_a_renumbered_folder_is_searched_by_date_again():
    box = FakeMailbox(uidvalidity=8)
    box.add(vendor_emails.build(_case("single_labelled"), 0))
    since = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
    _adapter(box, {"uidvalidity": 7, "last_uid": 40}).fetch(since)
    assert box.searches == ["since 2026-09-27"]


def test_a_big_backlog_is_read_oldest_first_over_several_runs():
    box = FakeMailbox()
    for index in range(5):
        box.add(vendor_emails.build(_case("single_unlabelled"), index))
    result = _adapter(box, max_messages=2).fetch(None)
    assert result.cursor["last_uid"] == 2
    assert result.details["left_for_next_run"] == 3


def test_each_requirement_keeps_the_email_intro_signature_and_sender():
    box = FakeMailbox()
    box.add(vendor_emails.build(_case("fields_three"), 0))
    postings = _adapter(box).fetch(None).postings
    assert [p.external_id for p in postings] == [
        f"<fields_three.0@fixtures.staffpilot.example.com>#{n}" for n in (1, 2, 3)
    ]
    for posting in postings:
        assert "Below are our current C2C requirements" in posting.body
        assert "Priya Sharma" in posting.body
        assert posting.sender_email == "priya@brightpath-it.example.com"
        assert posting.sender_name == "Priya Sharma"
        assert posting.source_message_id == "<fields_three.0@fixtures.staffpilot.example.com>"
        assert posting.raw["parts"] == 3 and posting.raw["split_rule"] == "fields"
    assert postings[0].location_text == "Charlotte, NC"
    assert len({p.content_hash for p in postings}) == 3


def test_an_email_without_a_title_label_takes_its_title_from_the_subject():
    box = FakeMailbox()
    box.add(vendor_emails.build(_case("single_unlabelled"), 0))
    [posting] = _adapter(box).fetch(None).postings
    assert posting.title == "Senior Python Developer | Remote | C2C"


def test_the_agencys_own_messages_are_skipped():
    box = FakeMailbox()
    own = vendor_emails.Case("own", "RE: Java", "Sending the resume now.", sender=MAILBOX)
    box.add(vendor_emails.build(own, 0))
    result = _adapter(box).fetch(None)
    assert result.postings == [] and result.details["skipped"] == {"own_message": 1}


def test_the_original_message_is_kept_for_each_email_with_requirements():
    box = FakeMailbox()
    raw = vendor_emails.build(_case("numbered_parens"), 0)
    box.add(raw)
    result = _adapter(box).fetch(None)
    assert result.originals == {"<numbered_parens.0@fixtures.staffpilot.example.com>": raw}


def test_a_connection_test_tries_once_with_a_short_timeout():
    box = FakeMailbox()
    box.load_fixtures()
    message = _adapter(box).health_check()
    assert message == f"Connected to INBOX: {len(vendor_emails.CASES)} messages."
    assert box.connections[-1]["attempts"] == 1 and box.connections[-1]["timeout"] == 15.0


def test_a_source_without_a_password_says_so():
    with pytest.raises(SourceConfigError, match="app password"):
        _adapter(FakeMailbox(), secret=None).fetch(None)
