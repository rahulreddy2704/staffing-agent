"""Read-only access to a mailbox over IMAP (BS1 vendor requirement inboxes).

Works with Gmail and Google Workspace (an app password, which needs 2-Step Verification) and
with most hosted mail. Microsoft 365 refuses password logins over IMAP; it needs OAuth.

The folder is opened read-only and messages are fetched with BODY.PEEK, so nothing is marked
read, moved or deleted. Messages are addressed by UID; UIDVALIDITY tells the caller when the
server renumbered them.
"""

import imaplib
import ipaddress
import logging
import re
import socket
import ssl
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from app.core.config import get_settings
from app.modules.integrations.errors import (
    CredentialsRejectedError,
    RequestRejectedError,
    ServiceUnavailableError,
)

logger = logging.getLogger(__name__)

FETCH_BATCH = 25
CONNECT_ATTEMPTS = 3
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_UID = re.compile(rb"\bUID (\d+)")


@dataclass(frozen=True, slots=True)
class MailboxMessage:
    uid: int
    raw: bytes


class Mailbox(Protocol):
    uidvalidity: int | None

    def message_count(self) -> int: ...

    def uids_after(self, uid: int) -> list[int]: ...

    def uids_since(self, day: date) -> list[int]: ...

    def fetch(self, uids: list[int]) -> list[MailboxMessage]: ...


def imap_date(day: date) -> str:
    """An IMAP SEARCH date (e.g. 29-Sep-2026). strftime's %b follows the locale; IMAP doesn't."""
    return f"{day.day}-{_MONTHS[day.month - 1]}-{day.year}"


def quote_folder(folder: str) -> str:
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


class ImapMailbox:
    """One selected folder on an open, logged-in connection."""

    def __init__(self, conn: imaplib.IMAP4, folder: str) -> None:
        self._conn = conn
        self.folder = folder
        status, data = conn.select(quote_folder(folder), readonly=True)
        if status != "OK":
            raise RequestRejectedError(f"The mailbox has no folder named {folder!r}.")
        self._count = int(data[0]) if data and data[0] and data[0].isdigit() else 0
        _, validity = conn.response("UIDVALIDITY")
        value = validity[0] if validity else None
        self.uidvalidity = int(value) if value and value.isdigit() else None

    def message_count(self) -> int:
        return self._count

    def _search(self, criteria: str) -> list[int]:
        status, data = self._conn.uid("SEARCH", None, criteria)
        if status != "OK":
            raise ServiceUnavailableError("The mail server couldn't search the folder.")
        return sorted({int(uid) for uid in (data[0] or b"").split()})

    def uids_after(self, uid: int) -> list[int]:
        # "n:*" still returns the newest message when every UID is below n, so filter.
        return [found for found in self._search(f"UID {uid + 1}:*") if found > uid]

    def uids_since(self, day: date) -> list[int]:
        return self._search(f"SINCE {imap_date(day)}")

    def fetch(self, uids: list[int]) -> list[MailboxMessage]:
        messages = []
        for start in range(0, len(uids), FETCH_BATCH):
            batch = ",".join(str(uid) for uid in uids[start : start + FETCH_BATCH])
            status, data = self._conn.uid("FETCH", batch, "(BODY.PEEK[])")
            if status != "OK":
                raise ServiceUnavailableError("The mail server couldn't return the messages.")
            for item in data:
                if not isinstance(item, tuple) or len(item) < 2:
                    continue
                found = _UID.search(item[0])
                if found:
                    messages.append(MailboxMessage(int(found.group(1)), item[1]))
        return sorted(messages, key=lambda message: message.uid)

    def append(self, raw: bytes, when: datetime) -> None:
        """Add a message to the folder (scripts/load_test_inbox.py fills a test inbox)."""
        status, _ = self._conn.append(
            quote_folder(self.folder), None, imaplib.Time2Internaldate(when), raw
        )
        if status != "OK":
            raise RequestRejectedError("The mail server refused the message.")


def check_public_host(host: str) -> None:
    """Refuse a server that resolves to a private, loopback or reserved address, so an agency
    can't point the worker at internal services. Production only (dev may use a local server)."""
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror:
        raise RequestRejectedError(f"Couldn't find the mail server {host!r}.") from None
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if not ip.is_global:
            raise RequestRejectedError(f"The mail server {host!r} isn't a public address.")


def _login(host: str, port: int, username: str, password: str, timeout: float) -> imaplib.IMAP4:
    try:
        conn = imaplib.IMAP4_SSL(host, port, timeout=timeout)
    except socket.gaierror:
        raise RequestRejectedError(f"Couldn't find the mail server {host!r}.") from None
    except (TimeoutError, ConnectionError, ssl.SSLError, OSError) as exc:
        raise ServiceUnavailableError(
            f"Couldn't reach the mail server {host}:{port} ({type(exc).__name__})."
        ) from None
    try:
        conn.login(username, password)
    except imaplib.IMAP4.abort:
        raise ServiceUnavailableError("The mail server closed the connection.") from None
    except imaplib.IMAP4.error:
        # The server's wording varies ("AUTHENTICATIONFAILED", "Invalid credentials").
        raise CredentialsRejectedError(
            "The mail server rejected the username or password. For Gmail, use an app password."
        ) from None
    return conn


@contextmanager
def connect(
    host: str,
    port: int,
    username: str,
    password: str,
    folder: str,
    *,
    timeout: float = 30.0,
    attempts: int = CONNECT_ATTEMPTS,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[ImapMailbox]:
    """Log in and open `folder` read-only. Connection failures are retried with backoff."""
    if get_settings().environment == "production":
        check_public_host(host)
    for attempt in range(1, attempts + 1):
        try:
            conn = _login(host, port, username, password, timeout)
            break
        except ServiceUnavailableError:
            if attempt == attempts:
                raise
            logger.warning("imap connect to %s failed (attempt %d); retrying", host, attempt)
            sleep(2.0 * 3 ** (attempt - 1))
    try:
        try:
            yield ImapMailbox(conn, folder)
        except (imaplib.IMAP4.abort, TimeoutError, ConnectionError, OSError) as exc:
            raise ServiceUnavailableError(
                f"The mail server connection dropped ({type(exc).__name__})."
            ) from None
        except imaplib.IMAP4.error as exc:
            raise RequestRejectedError(f"The mail server refused a command: {exc}"[:300]) from None
    finally:
        with suppress(imaplib.IMAP4.error, OSError):
            conn.logout()
