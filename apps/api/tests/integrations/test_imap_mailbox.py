"""The IMAP client, against a fake imaplib connection: read-only access, UID handling,
retries and the errors a recruiter sees."""

import imaplib
import socket
from datetime import date
from types import SimpleNamespace

import pytest

from app.modules.integrations import imap_mailbox
from app.modules.integrations.errors import (
    CredentialsRejectedError,
    RequestRejectedError,
    ServiceUnavailableError,
)


class FakeImap:
    instances: list["FakeImap"] = []
    fail_connect: list[Exception] = []
    fail_login: Exception | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        if FakeImap.fail_connect:
            raise FakeImap.fail_connect.pop(0)
        self.host, self.port, self.timeout = host, port, timeout
        self.commands: list[tuple] = []
        self.logged_out = False
        FakeImap.instances.append(self)

    def login(self, username: str, password: str) -> tuple:
        if FakeImap.fail_login:
            raise FakeImap.fail_login
        return "OK", [b"Logged in"]

    def select(self, folder: str, readonly: bool = False) -> tuple:
        self.commands.append(("select", folder, readonly))
        if folder == '"Missing"':
            return "NO", [b"Unknown folder"]
        return "OK", [b"3"]

    def response(self, code: str) -> tuple:
        return code, [b"4242"]

    def uid(self, command: str, *args: object) -> tuple:
        self.commands.append(("uid", command, *args))
        if command == "SEARCH":
            # "UID 11:*" on a folder whose newest UID is 10 still returns 10.
            return "OK", [b"10" if args[1] == "UID 11:*" else b"8 9 10"]
        return "OK", [
            (b"1 (UID 9 BODY[] {5}", b"first"),
            b")",
            (b"2 (UID 10 BODY[] {6}", b"second"),
            b")",
        ]

    def logout(self) -> tuple:
        self.logged_out = True
        return "BYE", []


@pytest.fixture(autouse=True)
def fake_imap(monkeypatch):
    FakeImap.instances, FakeImap.fail_connect, FakeImap.fail_login = [], [], None
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeImap)
    return FakeImap


def _open(folder: str = "INBOX", **options):
    return imap_mailbox.connect(
        "imap.example.com", 993, "bench@agency.example.com", "pw", folder,
        sleep=lambda _: None, **options,
    )  # fmt: skip


def test_the_folder_is_opened_read_only_and_messages_are_peeked():
    with _open("Vendor Reqs") as box:
        assert box.uidvalidity == 4242 and box.message_count() == 3
        messages = box.fetch([9, 10])
    conn = FakeImap.instances[0]
    assert conn.commands[0] == ("select", '"Vendor Reqs"', True)
    assert ("uid", "FETCH", "9,10", "(BODY.PEEK[])") in conn.commands
    assert [(m.uid, m.raw) for m in messages] == [(9, b"first"), (10, b"second")]
    assert conn.logged_out


def test_uids_after_ignores_the_newest_message_imap_returns_anyway():
    with _open() as box:
        assert box.uids_after(10) == []
        assert box.uids_after(7) == [8, 9, 10]


def test_date_searches_use_english_month_names():
    assert imap_mailbox.imap_date(date(2026, 9, 5)) == "5-Sep-2026"
    with _open() as box:
        box.uids_since(date(2026, 12, 1))
    assert ("uid", "SEARCH", None, "SINCE 1-Dec-2026") in FakeImap.instances[0].commands


def test_a_wrong_password_is_reported_without_retrying():
    FakeImap.fail_login = imaplib.IMAP4.error("AUTHENTICATIONFAILED")
    with pytest.raises(CredentialsRejectedError, match="app password"), _open():
        pass
    assert len(FakeImap.instances) == 1


def test_an_unknown_folder_is_reported():
    with pytest.raises(RequestRejectedError, match="Missing"), _open("Missing"):
        pass


def test_connection_failures_are_retried_then_reported():
    FakeImap.fail_connect = [TimeoutError(), ConnectionResetError()]
    with _open() as box:
        assert box.message_count() == 3
    FakeImap.fail_connect = [TimeoutError()] * 3
    with pytest.raises(ServiceUnavailableError, match="Couldn't reach"), _open():
        pass
    FakeImap.fail_connect = [TimeoutError()]
    with pytest.raises(ServiceUnavailableError), _open(attempts=1):
        pass


def test_an_unknown_host_is_a_settings_problem():
    FakeImap.fail_connect = [socket.gaierror()]
    with pytest.raises(RequestRejectedError, match="Couldn't find"), _open():
        pass


def test_production_refuses_private_mail_servers(monkeypatch):
    production = SimpleNamespace(environment="production")
    monkeypatch.setattr(imap_mailbox, "get_settings", lambda: production)
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port: [(None, None, None, "", ("10.0.0.5", 0))]
    )
    with pytest.raises(RequestRejectedError, match="isn't a public address"), _open():
        pass
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda host, port: [(None, None, None, "", ("142.250.1.108", 0))]
    )
    with _open() as box:
        assert box.message_count() == 3
