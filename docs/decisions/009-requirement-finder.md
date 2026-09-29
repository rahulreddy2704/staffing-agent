# 009: C2C requirement finder: rule-based terms, word-set duplicates, expiry by date (BS2)

**Status:** accepted (BS2, 2026-09-29).

## Decisions

### Requirements are job orders

A vendor requirement is a `job_orders` row with `kind = external_requirement`:
- C2's parser, search vector, grounding and "recruiter edits win" rule apply unchanged.
- C3 and BS3 matching read one table.
- The requirement page can reuse the job page's parts.

`GET /jobs` shows client job orders only, so the Jobs page isn't flooded. A requirement opens
at intake (`active`); nothing about it needs activating.

### Terms by rules, not the LLM

Tax terms, visas and third-party rules come from `requirements/classifier.py`:
- **Why rules:**
  - Vendors state these in a few dozen stock phrases.
  - A recruiter must see why a role is hidden, so every verdict cites its clause.
  - It works while Claude credits are blocked, and it costs nothing per posting at inbox
    volume.
- **How it reads:** runs of terms ("USC/GC", "C2C or W2") get a polarity from the words
  around them: refused, exclusive, labelled, fine or plain.
  - Short tokens (TN, GC, OPT, CPT, L2, EAD, H4) count only in a visa context.
  - The body outranks an email's subject line.
- **Measured:** on 50 postings written and labelled separately from the rules, the first run
  got C2C right on 98% and visas on 100%. Five general fixes then brought every field to
  100%, so that set is now tuned rather than blind.
- **What's left:** the agency's real inbox is the next test. Postings the rules can't settle
  keep `c2c_allowed = null` and show under "C2C or not stated". An LLM second opinion for those
  can come later.

### One column each for visa allowed and C2C

The plan listed `visa_allowed` and `is_c2c`. C2 already had `work_auth_allowed` and
`c2c_allowed` with the same meaning, and C3's hard filter reads `work_auth_allowed`. Two
columns would drift apart, so requirements use C2's columns, and the classifier writes them.
- On work authorization, only a restriction the classifier found replaces the parser's
  grounded value.
- On C2C, a classifier verdict replaces the parser's.
- New columns: `work_auth_blocked`, `tax_terms`, `c2c_confidence`, `third_party_ok` and
  `classification` (the evidence).

### Duplicates by content words, with gates

The first design compared three-word shingles. It found none of the 12 same-role pairs in the
fixture set, because vendors reword and reorder bullets. The design now:
- **Compares content-word sets:** stop words and recruiting boilerplate are removed, and the
  score is the share of the shorter posting's words found in the other.
- **Uses gates:** state, city, named end client and seniority must agree, and two titles
  can't each use a word the other posting never mentions.
- **Thresholds:** 0.7 decides alone, 0.6 needs matching titles, 0.45 needs matching titles
  and end client.
- **Result:** 12 of 12 pairs found, with 0 wrong merges among 6 near misses. The hardest near
  miss was the same client, city and vendor, SAP SD instead of MM.

Grouping runs at intake and again after the parse. A recruiter can take a posting out of a
wrong group.

### Expiry is a date, not a status

`expires_at` is the posting date plus `REQUIREMENT_FRESH_DAYS` (14). The feed and BS3 use
`is_open()`. A status would need a nightly job and an activity per requirement, and "closed"
already means a person closed it.

Nothing expires a posting early for "disappearing". Email postings are read once. A board
search only returns postings from its posted-within window (1 day by default), so a posting
that's still open drops out of the results after a day and would look gone.

### Vendors are their own table

`job_orders.vendor_id` → `vendors`, found by email domain, then by normalized name. Free-mail
domains never identify a vendor. BS5 references vendors for submissions, and BS6 their
response rates.

### BS1's postings become requirements in a task

After a source run stores new raw postings, it queues `requirements.ingest_postings`. The run
transaction stays as BS1 designed it: one per run, one activity. The task makes one
requirement per raw posting, one transaction each, under the agency's intake lock, and
`UNIQUE (agency_id, raw_posting_id)` backs that up. Postings stored before the hookup are
made on the next run, unless they're already stale.

A board's structured fields are given to the classifier as labelled lines. Dice's
`THIRD_PARTY` reads as C2C, following ADR 008. So the evidence shows exactly what came from
the board.

## Deferred

- A MinHash signature per row, once volume makes Python comparison slow.
- An LLM second opinion for postings the rules leave unknown.
