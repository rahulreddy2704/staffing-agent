# 004: Candidate parsing, duplicates and search (C1)

**Status:** accepted (C1, 2026-09-28).

## Decisions

### Parsing: extraction only, then grounding

- Claude parses each resume with the versioned `resume_parse` prompt into a strict schema
  (`LLMClient.structured`).
  - The schema has no free-text fields to invent in.
  - It has no protected attributes: no age, date of birth, gender, photo or nationality.
- After the call, `ground()` drops every value that doesn't appear in the resume text:
  - names, emails, phones, titles, companies, schools, certifications and skills;
  - the summary, which must be the resume's own words;
  - the work-authorization statement.

  The comparison ignores case, spacing and hyphenation, because PDF text is messy. What was
  dropped is kept with the parse.
- Years of experience are calculated in code from the parsed dates (overlaps counted once),
  not asked of the model.
- Effort is `low`. Extraction doesn't need deep reasoning, and a resume batch is high volume.
  Raise it if the accuracy eval says so.

**Why:** rule 6 ("never invent candidate experience") needs an enforcement point that doesn't
depend on the model behaving. A value that isn't in the source can't survive grounding. The
price is some false drops, such as a skill the model normalized ("AWS" for "Amazon Web
Services"), and a missing skill is much cheaper than an invented one.

### A parse creates or merges the candidate; uploads don't

- A resume upload creates only a `candidate_resumes` row.
- The candidate is created, or found, after parsing, when the email, phone and name are known.

This avoids placeholder candidates that later have to be merged away.

### Duplicates

- **Match order:** email, phone, LinkedIn, then fuzzy name.
- **Fuzzy name:** needs a corroborating signal (same city and state, or a shared employer).
  Merging two different people corrupts both records, which is worse than a duplicate a
  recruiter can spot.
- **Serialization:** find-then-create runs under a per-agency advisory lock. Unique indexes
  can't express "same person" across arrays of emails and phones, or across fuzzy names. The
  lock is held only for the database work (milliseconds), never during the LLM call.
- **Identical files:** matched by SHA-256 within an agency and recorded as `duplicate` without
  another LLM call.

### Merge rules

| Source | Rule |
|---|---|
| Newer resume | Newest value wins, except fields a recruiter edited (`edited_fields`) |
| CSV row | Fills blanks only |
| Any source | Emails, phones and skills are unioned |
| Any source | `email_opt_out` can only be switched on; `do_not_use` status is kept |
| Any source | SMS consent is granted only by a CSV row that creates a new candidate (TCPA: a merge must never re-enable texting someone who opted out) |

### Storage

- Resume and CSV files go through `integrations/file_storage.py`:
  - **`local`:** a directory the API and worker share; development only, refused in production.
  - **`s3`:** any S3-compatible store, with server-side encryption.
- Keys are app-generated (`agencies/<agency>/resumes/<id>`), never filenames.
- The file endpoint streams through the API, so tenancy checks apply. PDFs are served inline
  for the viewer, with `X-Frame-Options: SAMEORIGIN`, `frame-ancestors 'self'` and `nosniff`.
  Word files download.

### Search

- Keyword search is Postgres full-text search.
  - It uses generated `tsvector` columns on candidates and on resume text.
  - It also matches exactly on skill, email and phone, because "C++" tokenizes to "c".
- The generated columns call two tiny `IMMUTABLE` SQL helpers (`sp_array_text`,
  `sp_lower_array`), because Postgres marks `array_to_string` only `STABLE`.
- `pg_trgm` isn't used: the portable Postgres build doesn't ship contrib extensions, and fuzzy
  name matching is done in Python on a small surname-indexed pool.

### Embeddings

- Voyage `voyage-4`, 1024 dimensions, one row per candidate, refreshed only when the embedded
  text changes.
- The text leaves out the name, contact details, location, work authorization and dates (rule
  7).
- No ANN index yet: C3 picks the strategy that works with row-level security
  ([ADR 002](002-tenancy.md), Limits).

### Request size

Starlette parses multipart bodies before FastAPI dependencies run, authentication included. A
limit inside the endpoint would come too late, so `BodySizeLimitMiddleware` refuses oversized
bodies first: by `Content-Length`, and while streaming.

### A C0 bug found on the way

SQLAlchemy fires `after_commit` when a SAVEPOINT is released, not only on the real commit. That
means `run_after_commit()` could have enqueued work before the outer transaction committed.
The callback now ignores nested transactions, and so does the test suite's `ActivityGuard`.
CSV imports use a SAVEPOINT per row, which exposed the bug.

## Deferred

| Item | Why it can wait | Where |
|---|---|---|
| Merging two existing candidates by hand | New duplicates are prevented; a UI to merge old ones needs its own review flow | Later |
| Deleting candidates, data retention | Privacy requests need a full deletion path (files, embeddings, activities) | C13 |
| Editing work history, education and certifications | They come from the resume; upload a newer resume to change them | Later |
| OCR for scanned PDFs | Scanned resumes fail with a clear message today | Later |
| Old `.doc` files | Rejected with a message to save as .docx or PDF | Later |
| Vector index and similarity search | The query pattern arrives with matching | C3 |
| Cleaning up orphaned files when a commit fails after upload | Rare; needs a periodic sweep | C13 |
| A CLI import script (`scripts/import_candidates_csv.py` in the plan) | The API and UI cover imports | Later |
| `make dev` with Docker | Docker Desktop is now installed but was not running; C1 was verified natively | Next session |
| Upgrading Next.js from 15.5 to 16 | Production builds of Next.js 15.5 sometimes drop a `<Link>` click made during hydration or while its prefetch is in flight ([vercel/next.js#98305](https://github.com/vercel/next.js/issues/98305), [#98684](https://github.com/vercel/next.js/issues/98684)); 16.3.4 fixes it. For now: `prefetch={false}` on candidate links, a full page load for "View candidates" after an import, and the e2e test waits for the page to settle | Owner's call; a framework upgrade touches every page |
