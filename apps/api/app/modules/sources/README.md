# sources module (BS1)

Requirement sources bring C2C requirements in automatically. A source is a vendor inbox or a
job board searched through a data provider. Each run stores what it found as `raw_postings`
(one row per requirement), skipping exact repeats. BS2 turns raw postings into requirements:
a run that stored new ones queues `requirements.ingest_postings` (see the requirements module).

## Adapters (`adapters/`)

Every source is a `SourceAdapter` (CLAUDE.md rule 16):
- `fetch(since) -> FetchResult`: the postings, the cursor for the next run, and notes;
- `health_check() -> str`: the "Test connection" message.

They are registered by `(adapter, provider)` in `adapters/__init__.py`. Each adapter has a
Pydantic settings model (`CONFIG`), which also drives the settings form (`/sources/catalog`).

| Adapter | Provider | Credential | Reads |
|---|---|---|---|
| `email_inbox` | `imap` | app password | A mailbox folder, read-only. UIDs after the cursor; the first run looks back `initial_days` |
| `dice` | `apify` | Apify API token | The Dice scraper actor: one search per keyword, "Third Party" (C2C) roles by default |
| `indeed`, `linkedin` | `theirstack` | TheirStack API key | TheirStack's licensed feed: one search per keyword, filtered by the board's domain and a C2C description pattern |
| `public_site` | `scrapling` | none | The free path. Up to 5 listing pages the site publishes; up to 10 same-site posting pages per run. Reads with `integrations/public_fetch.py` (robots.txt, a bot User-Agent, 5 s between reads of one host). A refusal (robots, 401/403/429, a verification challenge) is never retried with anything else; the run then hands over to `fallback_source_id`, a paid source, once |

The free path doesn't use stealth, fingerprint spoofing, challenge solving, proxies or logins.
Dice, Indeed and LinkedIn disallow automated access, so they only ever use the paid providers.
Dice also runs only for agencies listed in env `APIFY_DICE_ALLOWED_AGENCY_IDS` (ADR 029; empty by default, operator-set, not editable in agency settings). Any other agency's run is refused, recorded as `source.failed`.

Board searches come from the source's `keywords`, plus, with `bench_searches` on, the titles
of consultants who are on the bench or being marketed, most common first (`keywords.py`, at
most 10 searches a run). A run with nothing to search fails with a reason.

Network calls are in `integrations/imap_mailbox.py` and `integrations/job_data.py`:
- Rate limits, 5xx and timeouts are retried with backoff.
- A connection test tries once, with a 15-second timeout.
- `integrations/errors.py` messages are safe to show.

Adding a source means one adapter class and one registry line. A new `provider` or
`adapter` value also needs its CHECK constraint changed in a migration.

## Vendor emails

- `vendor_email.py` reads the message and flags auto-replies, bounces, empty messages and
  the agency's own mail as skipped.
- `splitting.py` splits multi-requirement emails. The rules are HTML tables, repeated
  "Job Title:" labels, numbered or "Requirement 2" headers, and separators. The intro and
  signature go on every part, and nothing is rewritten.
- A single-requirement email gets the text of any PDF or Word attachment (C2's extraction).
- The original message is stored in file storage (`raw_postings.file_key`).
- The fixture set is `tests/modules/sources/vendor_emails.py`: 24 labelled emails.
  `scripts/load_test_inbox.py` loads the same emails into a real test mailbox.

## Runs (`runner.py`, `tasks.py`)

1. Celery beat runs `sources.dispatch_due` every 5 minutes.
2. `lookup_due_sources` (SECURITY DEFINER, ids only) finds enabled sources whose
   `next_run_at` has passed, across agencies.
3. One `sources.run_source` task is queued per source, so one failure doesn't stop the others.
4. A run takes the source's advisory lock (one run at a time), then fetches outside any
   transaction.
5. One transaction writes the new postings, a `source_runs` row, the source's status and one
   `source.ran` or `source.failed` activity.

**Repeats:**
- The same `content_hash` (title, sender or company, and body) anywhere in the agency is a
  repeat.
- So is the same `external_id` from this source.
- A repeat only updates `last_seen_at`.

**Failures:**
- The error is shown on the settings page as it was raised: a wrong password, an unknown
  folder, a refused key.
- `consecutive_failures` doubles the wait before the next run, up to a day.
- Unexpected errors are logged, and the user sees a generic message.

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/sources/catalog` | signed in | Every adapter/provider pair with its label, credential label and settings fields |
| GET | `/sources` | signed in | `{items}`, each with `has_secret`, `posting_count`, `last_run` |
| POST | `/sources` | owner, admin | `{name, adapter, provider, config, secret?, schedule_minutes, enabled}`. Turning it on needs the secret |
| GET | `/sources/{id}` | signed in | One source |
| PATCH | `/sources/{id}` | owner, admin | Any of name, config (replaces it), secret (write-only), schedule_minutes, enabled. Changing the mailbox resets the cursor |
| DELETE | `/sources/{id}` | owner, admin | Only without postings (409 "turn it off instead") |
| POST | `/sources/{id}/test` | owner, admin | `{ok, message}` from the adapter's health check. Nothing is stored |
| POST | `/sources/{id}/run` | signed in | Queue a run now (202). 429 within 2 minutes of the last run |
| GET | `/sources/{id}/runs` | signed in | The last 20 runs |
| GET | `/raw-postings` | signed in | `source_id`, `q` (title, company, sender), `limit`, `offset` → `{items, total}` |
| GET | `/raw-postings/{id}` | signed in | One posting with its body and provider fields |

## Settings

- `SECRETS_ENCRYPTION_KEY` (required in production) encrypts `sources.secret_encrypted`.
  The API never returns a secret.
- In production, IMAP hosts on private or reserved addresses are refused.
