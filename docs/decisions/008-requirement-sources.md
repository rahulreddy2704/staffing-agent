# 008: Requirement sources: IMAP inboxes, provider-backed job boards, one scheduler (BS1)

**Status:** accepted (BS1, 2026-09-29).

## Decisions

### Vendor inboxes over IMAP first

The plan named the Gmail and Outlook APIs. Rahul chose IMAP with an app password for the
first adapter:
- It needs no OAuth app. Google's read-only Gmail scope is "restricted": production use needs
  a security review, and testing-mode sign-ins expire every 7 days.
- A Gmail or Workspace test inbox takes five minutes to set up.
- **The cost:** Microsoft 365 refuses password logins over IMAP. A Graph (OAuth) mailbox
  client can be added behind the same `Mailbox` interface when a pilot inbox needs it.

The folder is opened read-only and messages are fetched with `BODY.PEEK`, so nothing is
marked read, moved or deleted.

Each run reads the UIDs after the last one seen (`sources.cursor`). If the server renumbers
the folder (UIDVALIDITY changes), the run searches by date from a day before the last
success. Repeats are skipped when stored, so re-reading is harmless.

### Splitting emails by rules, not an LLM

Vendors often list several requirements in one email. `sources/splitting.py` splits them
with four rules:
- HTML tables;
- repeated title labels;
- numbered or "Requirement 2" headers;
- separator lines.

A part never contains rewritten text. The vendor's intro and signature are copied onto
every part, because BS2 needs the contact details.

**Why rules:**
- Inbox volume is high (hundreds of emails a day), so an LLM call per email is costly.
- Claude credits are blocked right now.
- BS2 parses every part with the C2 parser anyway.

The rules are measured on 24 labelled fixture emails (`tests/modules/sources/vendor_emails.py`).
An LLM fallback for emails the rules can't read is a later option.

### Job boards through providers only

| Board | Provider | Why |
|---|---|---|
| Dice | Apify actor (`sian.agency/dice-jobs-scraper` by default) | No licensed feed exists. Dice's terms forbid scraping, so the agency turns this on knowingly. Access is governed by ADR 029 (Dice allowlist), which is the controlling decision; the agency-level wording here is superseded. ADR 029 is Accepted but NOT YET IMPLEMENTED (no allowlist check in `adapters/dice.py` as of 2026-12-12) |
| Indeed, LinkedIn | TheirStack (licensed feed), filtered by URL domain | LinkedIn enforces its no-scraping terms, so no scraper is used |

- **Dice filter:** Dice's "Third Party" employment type is its corp-to-corp flag, and it's on
  by default.
- **TheirStack filter:** a description pattern (C2C, corp to corp, third party).
- **Cost control:** providers charge per result, so each search is capped
  (`max_results_per_search`, at most 10 searches).
- **Searches:** the source's own list, then (with "Also search for the bench's roles") the
  titles of consultants on the bench or being marketed, most common first. At most 10 per run.

### One scheduler, one task per source

Celery beat's schedule is static, so per-source schedules live in the database instead:
- `sources.dispatch_due` runs every 5 minutes.
- It finds due sources across agencies with `lookup_due_sources`, a SECURITY DEFINER
  function returning ids only. This is the first lookup that takes no key.
- It queues one `sources.run_source` task per source, so a slow or failing source can't hold
  up the others.

A run holds a Postgres advisory lock on its own connection. A crashed worker's lock goes with
the connection. There is no "running" row that could get stuck.

**Transactions:** the fetch happens outside any transaction. One transaction then writes:
- the new postings;
- the run row;
- the source's status;
- one activity.

**Retries:**
- Transient errors (429, 5xx, timeouts, a dropped connection) are retried with backoff
  inside the integration clients.
- A failed run doubles the wait before the next run, up to a day.
- A wrong password or bad settings fail at once, with a message the recruiter can act on.

### Exact repeats

A raw posting is stored once per `content_hash`:
- The hash covers title, sender (emails) or company (boards), and body.
- The same vendor resending the same requirement is skipped.
- Another vendor's copy is kept; BS2 groups those.

The same item from one source, by board job id or `<Message-ID>#n`, is also stored once,
even if its text changed. A repeat only updates `last_seen_at`. Postings that stop appearing
are NOT expired early; expiry is by date per ADR 009 (posting date + `REQUIREMENT_FRESH_DAYS`).

### Credentials encrypted in the database

Mailbox passwords and provider keys belong to each agency, so they can't live in `.env`:
- They're encrypted with Fernet under `SECRETS_ENCRYPTION_KEY`, which production requires.
  Development derives the key from `SECRET_KEY`.
- The API never returns them, and the activity log records only that "secret" changed.
- In production, IMAP hosts that resolve to private addresses are refused, so an agency
  can't point the worker at internal services.

## Deferred

- Gmail API and Microsoft Graph mailboxes (OAuth).
- An LLM fallback for splitting.
- The live checks. The test inbox needs an app password
  (`scripts/load_test_inbox.py` loads the fixture emails). The board pull needs an Apify or
  TheirStack key.
