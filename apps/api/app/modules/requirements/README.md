# requirements module (BS2)

Vendor requirements become clean, deduplicated C2C requirements in a feed. A requirement
is a `job_orders` row with `kind = external_requirement`. It opens at intake (status
`active`) and stays in the feed until it expires or a recruiter closes it. The C2 parser reads
its skills, title, location and rates in a task, as it does for client job orders.

## Endpoints (under `/api/v1`)

| Method | Path | What |
|---|---|---|
| GET | `/requirements` | The feed, one entry per role. The filters are below. Returns `{groups: [{group_id, items}], total}`, where `total` counts roles |
| POST | `/requirements/intake/paste` | `{text, posting_url?, posted_at?}` → a requirement, classified at once, with its parse queued |
| GET | `/requirements/{id}` | Detail, plus `classification.evidence`, `is_open` and `also_posted_by` (the same role from other vendors) |
| PATCH | `/requirements/{id}` | A recruiter corrects the terms (`c2c_allowed`, `tax_terms`, `work_auth_allowed`, `work_auth_blocked`, `third_party_ok`) and the apply details (`apply_method`, `posting_url`, `vendor_contact_*`, `end_client`) or `expires_at`. Each changed field is locked against reclassification |
| POST | `/requirements/{id}/ungroup` | Take a posting out of a group it was wrongly put in |

C2's endpoints work on requirements too. Close one with `PATCH /jobs/{id}` `{status}`, read
it again with `POST /jobs/{id}/reparse`, and see its timeline at `GET /jobs/{id}/activity`.
`GET /jobs` lists client job orders only unless it's given `kind=external_requirement`.

### Feed filters

- `c2c`: `only` (default: C2C accepted), `include_unknown` (also postings that don't say),
  or `all`. "W2 only" and "no C2C" roles never show under `only`.
- `q`: full text (title, skills, description) and end client.
- `skill`: repeatable. Every skill given must be a must-have or nice-to-have, in any case.
- `visa`: a work authorization the role accepts. Either the role has no allowed list or the
  value is on it, and it isn't refused.
- `rate_min`: per hour. The posting's rate is `bill_rate`, else `pay_rate_max`; yearly rates
  are divided by 2080. Postings with no rate are left out while it's set.
- `location`: a city (contains) or a state (name or code).
- `remote`: repeatable `onsite` / `hybrid` / `remote`.
- `posted_within_days`: counts from `posted_at`, else `received_at`.
- `vendor_id`, `source_id` (a requirement source), and `include_expired`.
- Filters apply per posting, then postings are grouped. A group shows only its matching
  members, so a role that one vendor posts as C2C and another as W2 only shows the C2C one.

## How a posting is read

1. **The classifier** (`classifier.py`) uses rules, not the LLM. Vendors state terms in
   stock phrases, and a recruiter has to see why a role was hidden.
   - It finds tax terms, visas and third-party rules, then reads the words around each run
     of terms: refused ("No H1B", "C2C not allowed"), exclusive ("W2 only", "Visa: USC,
     GC", "must be a US citizen"), explicitly fine ("H1B OK") or plain.
   - Ambiguous tokens count only in a visa context. "Nashville, TN" is a state, "GC tuning"
     is garbage collection, "CPT coding" is medical and "opt out" is an unsubscribe.
   - The body outranks the email's `Subject:` line. A clause that says to ignore or
     disregard something is skipped.
   - Every verdict cites the clause it came from (`classification.evidence`), so nothing is
     decided from text that isn't there (rule 6).
   - `c2c_confidence` is 0.95 for an explicit statement, 0.8–0.9 when only W2 or 1099 is
     offered, and 0.7 for conflicts or a full-time role.
2. **The extractor** (`extract.py`) finds the vendor, contact, end client, apply method, link,
   and a title, location and work type from the posting's own lines.
   - The contact is the address the text asks resumes to go to, else the email's sender,
     else the signature's.
   - The vendor is found by email domain (free-mail domains never count), then by
     normalized company name. A new vendor is created on first sight (`vendors` module).
   - The end client comes from a labelled line. Placeholders ("Confidential", "Federal
     agency", "name shared at interview") are ignored.
   - The apply method is `portal` when the posting says to apply at a link, else `email`
     when resumes go to an address, `easy_apply` when the source says so, or `unknown`.
3. **Recruiter edits win.** Fields in `edited_fields` are never changed by reclassification.
4. **After the parse** (`after_parse()`, called from `jobs/pipeline.py` in the same
   transaction), the classifier's findings are put back, because the LLM wrote work
   authorization and C2C too. On work authorization, only a restriction the classifier found
   replaces the parser's value. A requirement still on its own is then compared again for
   duplicates, now that its title is known.

## Duplicate groups (`dedupe.py`)

The same role reaches the agency from several vendors, each with its own greeting, rate,
contact and signature, and often reworded or reordered bullets.
- **The wording test:** the share of the shorter posting's content words (stop words and
  recruiting boilerplate removed) found in the other.
- **At 0.7** the wording decides alone. From 0.6 the titles must also name the same role.
  From 0.45 both must also name the same end client.
- **Gates:** different states, cities or named end clients, senior vs junior, or titles that
  each use a word the other posting never mentions ("Java Developer" vs "Python Developer" on
  one vendor template) keep two postings apart.
- **Where it runs:** at intake and again after the parse, under a per-agency advisory lock,
  against open requirements received in the last 14 days (the newest 500, in the same state
  or with no state).
- **Group ids:** every requirement has a `dedupe_group_id`. A new role's is its own id.
- **Scaling:** comparing descriptions in Python is fine at pilot volume. At thousands a day,
  store a MinHash signature per row and compare those.

## Freshness

`expires_at` = `posted_at` (or `received_at`) + `REQUIREMENT_FRESH_DAYS` (default 14). A
posting date in the future is ignored. A requirement is open while its status is `active` or
`on_hold` and it hasn't expired (`is_open()`, which BS3 uses too). Expiry isn't a status, so
nothing needs a nightly job.

## Activities

- `requirement.created`: `via` (`paste`, `inbox`, `board`), `c2c`, `vendor`, `duplicate`,
  `source_id`, `raw_posting_id`
- `requirement.updated`: `fields`
- `requirement.grouped`: `group_id` (after the parse found a duplicate)
- `requirement.ungrouped`: `group_id`, `others_group_id`
- `vendor.created`: see the vendors module
- C2's `job.parsed`, `job.parse_failed` and `job.status_changed` apply as usual.

## Measuring it

- **`tests/modules/requirements/test_classifier.py`** runs 50 labelled postings in
  `tests/fixtures/requirements` (38 vendor emails, 12 board posts: 25 C2C, 15 not, 10
  unknown). A separate pass wrote and labelled them without seeing the rules.
  - **First run:** C2C 98%, tax terms 96%, visas (allowed and refused both exact) 100%,
    third parties 100%.
  - **After five fixes:** 100% on every field. The fixes were: the body outranks the
    subject, "Contract - Independent" means 1099, portal instructions, placeholder clients,
    and a quoted retraction. The set is therefore no longer a blind measure. A sample of the
    agency's real inbox is the next check.
- **`test_dedupe.py`** runs 4 roles × 3 vendors plus 6 near misses in
  `tests/fixtures/requirements/dedupe`.
  - **First design** (3-word shingles): 0 of 12 pairs found.
  - **Now:** 12 of 12 found, with 0 wrong merges.

Decisions: [ADR 009](../../../../../docs/decisions/009-requirement-finder.md).

## From BS1's sources (`ingest.py`, `postings.py`, `tasks.py`)

1. **The trigger.** A source run that stored new raw postings queues
   `requirements.ingest_postings` for the agency after its commit (a call in
   `sources/runner.py`).
2. **The task.** It turns every raw posting that has no requirement yet into one:
   - oldest first, up to 100 per batch;
   - one transaction each, so a posting that fails is logged and skipped;
   - it queues itself again while more are waiting and the batch made progress.
3. **Postings from before this hookup** are picked up by the next run. Any past
   `REQUIREMENT_FRESH_DAYS` are skipped, so the feed isn't filled with expired roles.
4. **One requirement per raw posting.** The check runs under the agency's intake lock, and
   `UNIQUE (agency_id, raw_posting_id)` backs it up.
5. **Vendor emails** (`source = inbox`) keep their subject as a `Subject:` line on top,
   because vendors put terms there, though the body still outranks it. The sender is the
   contact unless the text names another address.
6. **Job boards** (`source = board`) get the board's own fields as labelled lines ahead of
   the description (`Job Title`, `Company`, `Location`, `Employment Type`).
   - Dice's `THIRD_PARTY` is its corp-to-corp flag, so it reads "C2C (Dice: Third Party)".
   - Dice's `easy_apply` means Easy Apply.
   - A board's remote or hybrid flag sets the work type.
   - Nothing else is added.
7. **Expiry is by age only.** Early expiry of board postings that "disappear" isn't done: a
   board search only returns postings from its posted-within window (1 day by default), so a
   still-open posting drops out of results after a day. Email postings are read once.
8. **In the feed,** `source_id` filters by source, and each requirement's `origin` names it.
