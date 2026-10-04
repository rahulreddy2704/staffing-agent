# candidates module

Gets an agency's candidates in, parsed and searchable:
- upload PDF or Word resumes, which Claude parses into structured profiles;
- import a CSV export from any ATS, with column mapping;
- merge duplicates instead of creating them twice;
- search and filter the database;
- view and edit a candidate's profile, resume and activity timeline.

## Endpoints (under `/api/v1`, all require a session)

| Method | Path | What |
|---|---|---|
| GET | `/candidates` | Search and filter: `q`, `skills` (all of), `location`, `work_authorization`, `status`, `contacted_since`, `not_contacted_since`, `never_contacted`, `sort` (`relevance`, `updated`, `name`), `limit`, `offset`. Returns `{items, total}` |
| GET | `/candidates/{id}` | Profile, resume versions, and work history, education and certifications from the current resume |
| PATCH | `/candidates/{id}` | Edit fields. Changed fields are locked against later parses. 409 if an email or phone belongs to another candidate |
| GET | `/candidates/{id}/activity` | Timeline of the candidate and their resumes |
| POST | `/candidates/{id}/resumes` | Upload a newer resume for this candidate (multipart `file`) |
| POST | `/candidate-imports/resumes` | Upload 1–25 resumes (multipart `files`, optional `import_id` to add to a batch). Bad files are rejected one by one, with a reason |
| POST | `/candidate-imports/csv` | Upload a CSV. Returns headers, sample rows and a suggested column mapping |
| POST | `/candidate-imports/{id}/start` | Confirm the mapping (`{"mapping": {"CSV header": "field" or null}}`) and queue the import |
| GET | `/candidate-imports` | Recent imports with progress |
| GET | `/candidate-imports/{id}` | One import: counts, per-resume status, CSV row errors, preview and mapping |
| GET | `/resumes?status=failed` | Resumes, e.g. the failed ones |
| GET | `/resumes/{id}` | Metadata, extracted text and the parse |
| GET | `/resumes/{id}/file` | The original file. PDFs are inline (framable by the same origin only); Word files download |
| POST | `/resumes/{id}/retry` | Re-queue a failed parse, or one stuck in `queued` for more than 15 minutes |

Body size limits run before anything reads the body (`app/core/limits.py`): 60 MB per resume
batch request, 11 MB for a single resume, 6 MB for a CSV, and 1 MB for everything else.

## How a resume becomes a candidate

1. **Upload** (`resumes.py`). The type is checked from the bytes (PDF or DOCX, at most 10 MB).
   The file goes to storage (`integrations/file_storage.py`) and a `candidate_resumes` row is
   created as `queued`. If this agency already parsed a file with the same SHA-256, the new
   row is marked `duplicate` straight away, with no LLM call.
2. **Parse** (`tasks.parse_resume` → `resumes.process_resume`), in three steps so no
   transaction is open during the LLM call:
   1. read the row;
   2. extract text (`extract.py`) and call Claude with the `resume_parse` prompt (`parsing.py`);
   3. under the agency's candidate lock, find a duplicate, create or merge the candidate, and
      store the parse.
3. **Ground** (`parsing.ground`). Every extracted value must appear in the resume text, or it
   is dropped and the drop is recorded in `parsed_json._dropped`. This covers names, emails,
   phones, titles, companies, schools, certifications, skills, the summary and the
   work-authorization statement. Rule 6: never invent experience.
4. **Embed** (`tasks.embed_candidates` → `embedding.py`). This runs after the commit. See
   "Search profile" below.

Failures are shown on the resume and can be retried:
- scanned or empty PDF;
- damaged or password-protected file;
- no name found;
- AI not configured;
- AI refused or returned invalid output.

A busy AI service or storage outage is retried by the task (5 times, with backoff) before it's
reported.

## Duplicates and merging (`dedup.py`)

- **Match order:** shared email → shared phone → same LinkedIn profile → fuzzy name.
- **Fuzzy name:** same surname and a compatible first name (Jon/Jonathan, nicknames, accents,
  initials), **plus** the same city and state or a shared employer. A name alone never merges.
- **Race safety:** matching and creating happen under `pg_advisory_xact_lock` per agency, so
  two copies of the same person in one batch can't both create a candidate.
- **A newer resume** becomes version N+1:
  - emails, phones and skills are unioned;
  - other fields take the newer value;
  - fields in `edited_fields` (a recruiter changed them) are never overwritten.
- **A CSV row** only fills blank fields. The cautious value always wins:
  - `email_opt_out` can be switched on, never off;
  - `do_not_use` status is kept;
  - the later `last_contacted_at` wins;
  - SMS consent (`sms_opt_in`) is only taken from a CSV for new candidates, never on a merge
    (TCPA), and only when the importer attested the agency holds written consent
    (`sms_consent_attested`); otherwise the column is dropped from the mapping. Each grant
    records `sms_consent_source`, `_at` and `_by_user_id` (R1).
- **Data requests** (`erasure.py`, owners and admins): `GET /candidates/{id}/export`,
  `DELETE /candidates/{id}` (refused once a submission went out), `POST
  /candidates/{id}/anonymise`. Contact suppressions survive a delete.

## Search profile (embeddings)

- **Text:** title, years of experience, summary, skills, recent roles, degrees and
  certifications.
- **Never included:** the name, contact details, location, work authorization or dates (rule
  7). Filters handle location and work authorization.
- **Model:** Voyage `voyage-4`, 1024 dimensions.
- **When:** a candidate is re-embedded only when that text changes (`content_sha256`).
- **Without a key:** without `VOYAGE_API_KEY`, embedding is skipped.
- **Index:** there's no vector index yet; C3 chooses one.

## Keyword search

- Postgres full-text search over:
  - the candidate (name, title, skills, location, summary);
  - the text of any of their resumes.
- Exact matches also count, for a skill ("C++"), an email or a phone number (any format).
- Filters: skills (all of, case-insensitive), location (city, state or "City, ST"), work
  authorization, status, and last contacted.

## Activities

- `candidate.created`
  - Actor: `ai` from a resume, `system` from a CSV.
  - Metadata: `via`, `resume_id` / `import_id`, `row`.
- `candidate.merged`
  - Metadata: `via`, `matched_on`, `fields`.
- `candidate.updated`
  - Actor: the user. Metadata: `fields`.
- `candidate.embedded`
  - Actor: `system`.
- `resume.uploaded`, `resume.parsed` (`ai`), `resume.parse_failed`, `resume.duplicate`,
  `resume.retry_requested`
- `import.created`, `import.started`, `import.completed`, `import.failed`

Activity metadata holds ids, filenames, field names and counts, not personal details.

## Checking parse accuracy

`scripts/eval_resume_parsing.py` uploads the 50 fixture resumes in `tests/fixtures/resumes`
through the real pipeline. It scores 14 fields per resume against `ground_truth.json` and exits
non-zero below 90% or if two people were merged. It needs `ANTHROPIC_API_KEY` (about 50 calls)
and uses a throwaway `<db>_eval` database. The fixtures come from
`scripts/generate_resume_fixtures.py`, which is deterministic.

Deferred items are listed in [ADR 004](../../../../../docs/decisions/004-candidates.md).
