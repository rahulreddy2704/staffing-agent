"""Vendor requirement emails from a shared inbox, read over IMAP.

Each run reads the messages that arrived after the last UID seen (the first run looks back
`initial_days`). An email listing several requirements becomes one posting per requirement
(sources/splitting.py); each keeps the vendor's intro and signature. Auto-replies, bounces
and the agency's own messages are skipped. Nothing in the mailbox is changed.
"""

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from pydantic import Field

from app.modules.integrations import imap_mailbox
from app.modules.jobs.intake import attachment_text
from app.modules.sources.adapters.base import (
    AdapterConfig,
    FetchedPosting,
    FetchResult,
    SourceConfigError,
)
from app.modules.sources.splitting import split_email
from app.modules.sources.vendor_email import VendorEmail, read_email, subject_title

MAX_BODY = 60_000
# A connection test runs inside a request: one try, a short timeout.
QUICK = {"attempts": 1, "timeout": 15.0}


class EmailInboxConfig(AdapterConfig):
    host: Annotated[
        str,
        Field(
            min_length=3,
            max_length=200,
            pattern=r"^[A-Za-z0-9.-]+$",
            title="IMAP server",
            description="imap.gmail.com for Gmail and Google Workspace",
        ),
    ] = "imap.gmail.com"
    port: Annotated[int, Field(ge=1, le=65535, title="Port")] = 993
    username: Annotated[
        str, Field(min_length=3, max_length=320, title="Mailbox address", description="The login")
    ]
    folder: Annotated[
        str,
        Field(
            min_length=1,
            max_length=200,
            title="Folder or label",
            description="INBOX, or a Gmail label such as Requirements",
        ),
    ] = "INBOX"
    initial_days: Annotated[int, Field(ge=1, le=30, title="Days to read on the first run")] = 3
    max_messages: Annotated[int, Field(ge=1, le=500, title="Most messages per run")] = 200


class EmailInboxAdapter:
    LABEL = "Email inbox (IMAP)"
    SECRET_LABEL = "App password"
    CONFIG = EmailInboxConfig

    def __init__(
        self,
        config: EmailInboxConfig,
        secret: str | None,
        cursor: dict[str, Any],
        *,
        connect: Callable[..., Any] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.config = config
        self._secret = secret
        self.cursor = cursor
        # Looked up here, not as a default argument, so tests can replace the client.
        self._connect = connect or imap_mailbox.connect
        self._now = now

    def _open(self, **options: Any) -> Any:
        if not self._secret:
            raise SourceConfigError("Add the mailbox's app password first.")
        c = self.config
        return self._connect(c.host, c.port, c.username, self._secret, c.folder, **options)

    def health_check(self) -> str:
        with self._open(**QUICK) as box:
            return f"Connected to {self.config.folder}: {box.message_count()} messages."

    def _new_uids(self, box: imap_mailbox.Mailbox, since: datetime | None) -> list[int]:
        last_uid = self.cursor.get("last_uid")
        if self.cursor.get("uidvalidity") == box.uidvalidity and isinstance(last_uid, int):
            return box.uids_after(last_uid)
        # First run, or the server renumbered the folder: search by date. Repeats are skipped
        # when stored, so looking back a day is safe.
        start = (
            since - timedelta(days=1)
            if since
            else self._now() - timedelta(days=self.config.initial_days)
        )
        return box.uids_since(start.date())

    def fetch(self, since: datetime | None) -> FetchResult:
        with self._open() as box:
            uids = sorted(self._new_uids(box, since))
            batch = uids[: self.config.max_messages]  # oldest first; the rest next run
            messages = box.fetch(batch)
            validity = box.uidvalidity

        result = FetchResult(postings=[])
        skipped: Counter[str] = Counter()
        split = 0
        for message in messages:
            email = read_email(message.raw, own_address=self.config.username)
            if email.skip_reason:
                skipped[email.skip_reason] += 1
                continue
            postings = self._postings(email)
            split += len(postings) > 1
            result.postings.extend(postings)
            result.originals[email.message_id] = message.raw

        last_uid = max(batch) if batch else self.cursor.get("last_uid")
        result.cursor = {"uidvalidity": validity, "last_uid": last_uid}
        result.skipped = sum(skipped.values())
        result.details = {
            "messages": len(messages),
            "split_emails": split,
            "skipped": dict(skipped),
            "left_for_next_run": len(uids) - len(batch),
        }
        return result

    def _postings(self, email: VendorEmail) -> list[FetchedPosting]:
        found = split_email(email.text, email.html)
        attached, names = attachment_text(email.as_inbound())
        single = len(found.requirements) == 1
        postings = []
        for n, requirement in enumerate(found.requirements, start=1):
            parts = [found.preamble, requirement.text, found.footer]
            if single:
                parts.append(attached)  # a JD attached to a multi-requirement email is ambiguous
            body = "\n\n".join(part for part in parts if part)[:MAX_BODY]
            title = requirement.title or (subject_title(email.subject) if single else None)
            postings.append(
                FetchedPosting(
                    external_id=f"{email.message_id}#{n}"[:500],
                    body=body,
                    title=title[:300] if title else None,
                    location_text=(requirement.location or "")[:200] or None,
                    posted_at=email.sent_at,
                    source_message_id=email.message_id,
                    sender_email=email.from_email,
                    sender_name=email.from_name,
                    raw={
                        "subject": email.subject,
                        "part": n,
                        "parts": len(found.requirements),
                        "split_rule": found.rule,
                        "attachments": names,
                    },
                )
            )
        return postings
