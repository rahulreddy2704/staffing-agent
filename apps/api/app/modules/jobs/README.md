# jobs module

Job orders, from "received" to "structured" in seconds. They arrive in three ways:
- a **manual form**;
- a **pasted job description**;
- an **email** to the agency's forwarding address (SendGrid Inbound Parse).

Claude reads the requirements, and a recruiter reviews, edits, assigns and activates the job.
`received_at` starts the time-to-submit clock.

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| POST | `/jobs/intake/paste` | signed in | `{text, client_id?, priority?}` → a draft job. The parse is queued and the job is returned right away |
| POST | `/jobs` | signed in | Type a job in (no LLM). The recruiter's fields are locked against later parses |
| GET | `/jobs` | signed in | Filters: `q` (title, skills, location, description, client name), `status`, `priority`, `owner` (a user id, `me` or `unassigned`), `client_id`, `kind` (`client_job_order` by default; vendor requirements have their own feed, see the requirements module), `sort` (`received`, `priority`, `updated`), `limit`, `offset` → `{items, total}` |
| GET | `/jobs/{id}` | signed in | Detail, plus `activation_problems`, `suggested_client_name` (a client the parse named that doesn't exist yet) and `intake_email` |
| PATCH | `/jobs/{id}` | signed in | Edit fields (they're locked against re-parses) and change status. `draft → active` is not allowed here |
| POST | `/jobs/{id}/activate` | signed in | Draft → active. Requires a title, at least one must-have, and a location or remote type. The activating user becomes the owner if there is none. Starts matching (see the matching module) |
| POST | `/jobs/{id}/reparse` | signed in | Read the description again (after a failure, or after editing the text) |
| GET | `/jobs/{id}/activity` | signed in | Timeline |
| GET | `/intake-address` | signed in | `{address: "jobs+<token>@INBOUND_EMAIL_DOMAIN", enabled}` |
| POST | `/intake-address/rotate` | owner, admin | A new token. Mail to the old address is ignored from then on |
| POST | `/inbound/email/{secret}` | **public** | The SendGrid Inbound Parse webhook |

**Status workflow:**
- `draft` → (activate) `active`
- `active` ⇄ `on_hold` (back to `active` runs matching again)
- `active` / `on_hold` → `filled` / `closed`
- A draft can only be closed (discarded).
- `filled` and `closed` are final.

## Intake by email (`intake.py`)

1. **The webhook.** SendGrid posts each message to `/inbound/email/<INBOUND_WEBHOOK_SECRET>`.
   - A wrong or missing secret gets a 404. Without the setting, the webhook is off.
   - The form becomes an `InboundEmail` in `integrations/inbound_email.py`, which holds all the vendor-specific field names.
2. **Finding the agency.** The `jobs+<token>@INBOUND_EMAIL_DOMAIN` recipient is resolved with `lookup_inbound_address`, a SECURITY DEFINER function that returns only the agency id. Unknown recipients get `200 {"status": "ignored"}`, so nothing leaks and SendGrid doesn't retry.
3. **Checks:**
   - A Message-ID the agency has already seen gets `duplicate`, because SendGrid retries deliveries.
   - `INBOUND_DAILY_LIMIT` messages per agency per day, then `limited`.
   - An email with no content gets `empty`.
4. **The draft.** It's `source=email`, with no owner, and `received_at` comes from the email's Date header (never in the future).
   - The description is: subject, sender, body (text, or HTML converted to text), then the text of any PDF or Word attachment (C1's extractor).
   - The raw fields go to file storage.
   - A `job_intake_emails` row records the sender, subject, SPF/DKIM results and attachment names.
5. **Parsing** is queued like a paste.

Anyone may email the address (a recruiter forwarding a client, or the client directly). Only drafts are created, and a person must activate them.

## Parsing (`parsing.py`, `pipeline.py`)

- **The call:** Claude, with the versioned `job_parse` prompt, in a Celery task. The LLM call runs outside any transaction.
- **Grounding** (`app/ai/grounding.py`, shared with resume parsing): every title, client name, skill, duration, interview process and work-authorization statement must appear in the text. So must every rate and the minimum years, as numbers (`$120,000` and `120k` both count). `c2c_allowed` is kept only if the text mentions C2C, W2 or 1099. Dropped values are recorded in `parsed_json._dropped`.
- **Normalization:** a skill in both lists stays a must-have. The pay range is ordered. A rate with no unit becomes yearly if it's in the thousands, otherwise hourly.
- **Recruiter edits win:** fields in `edited_fields` are never overwritten by a parse or re-parse.
- **Clients:** a parsed client name is linked to an existing client with the same normalized name. Otherwise it's offered as `suggested_client_name`, and a new client is never created automatically.
- **Failures:** a busy AI service is retried five times with backoff; other failures show on the job with a "Read again" action.
- **Vendor requirements (BS2):** the same parse runs on them. The requirements module then puts its classifier's work authorization and C2C findings back, in the same transaction (`requirements.after_parse`).

## Activities

- `job.created`: `via` = `manual`, `paste` or `email` (with `from`, `subject`)
- `job.parsed`: AI actor; `dropped`, `client_matched`, `kept_edits`
- `job.parse_failed`, `job.reparse_requested`
- `job.updated`: `fields`
- `job.activated`
- `job.status_changed`: `from`, `to`
- `intake_address.rotated`
- `client.created`, `client.updated`: see the clients module

## Measuring it

- **`scripts/eval_job_parsing.py`** (`make eval-jobs`): parses the 20 fixture job orders in `tests/fixtures/jobs` with real Claude calls. It needs `ANTHROPIC_API_KEY` and writes nothing to the database. It reports:
  - how often the must-haves match the human review (target 90% of jobs);
  - accuracy per field;
  - parse times (target under 15 seconds each).
- **`tests/modules/jobs/test_fixture_job_orders.py`** runs the same 20 through the real intake paths with the ground truth standing in for Claude. It checks the plumbing and that grounding keeps every correct value.

Decisions and deferrals: [ADR 005](../../../../../docs/decisions/005-job-intake.md).
