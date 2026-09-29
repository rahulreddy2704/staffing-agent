"""Fill a real test mailbox with the BS1 vendor-email fixtures (24 labelled emails: single and
multi-requirement, HTML tables, forwards, replies, an auto-reply and a bounce), so an email
inbox source can be checked end to end against a live IMAP server.

    cd apps/api && TEST_INBOX_PASSWORD=<app password> uv run python ../../scripts/load_test_inbox.py \
        --username bench.test@gmail.com --folder StaffPilot-Test

Use a throwaway mailbox: the messages are added to the folder (it must exist; in Gmail, a
label). Then add an "Email inbox (IMAP)" source for the same mailbox and folder, click Run
now, and expect the numbers this script prints. The password is read from the environment so
it never lands in shell history.
"""

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

API_DIR = next(
    path
    for path in (Path(__file__).resolve().parents[1] / "apps" / "api", Path("/app"))
    if (path / "alembic.ini").exists()
)
sys.path.insert(0, str(API_DIR))
os.environ.setdefault("ENVIRONMENT", "development")

from app.modules.integrations import imap_mailbox  # noqa: E402
from tests.modules.sources import vendor_emails  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--host", default="imap.gmail.com")
    parser.add_argument("--port", type=int, default=993)
    parser.add_argument("--username", required=True)
    parser.add_argument("--folder", default="INBOX")
    args = parser.parse_args()
    password = os.environ.get("TEST_INBOX_PASSWORD")
    if not password:
        print("Set TEST_INBOX_PASSWORD to the mailbox's app password.", file=sys.stderr)
        return 2

    with imap_mailbox.connect(args.host, args.port, args.username, password, args.folder) as box:
        # connect() opens the folder read-only for sources; appending needs no selected folder.
        for index, case in enumerate(vendor_emails.CASES):
            box.append(vendor_emails.build(case, index, to=args.username), datetime.now(UTC))
    requirements = vendor_emails.expected_postings()
    skipped = sum(1 for case in vendor_emails.CASES if case.skip)
    print(f"Added {len(vendor_emails.CASES)} emails to {args.folder}.")
    print(f"A source run should store {requirements} requirements and skip {skipped} messages.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
