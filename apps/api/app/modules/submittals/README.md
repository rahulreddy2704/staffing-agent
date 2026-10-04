# submittals module (C6)

A client-ready submittal in one click, and the approval queue it waits in. A submittal is a
BS5 submission (status `pending_approval`) plus a `submittal_packs` row, so rule 18, the
vendor-email sender and BS6's status tracking are reused. See
[ADR 016](../../../../../docs/decisions/016-submittal.md).

## Flow

1. **Make** (`POST /jobs/{job_id}/candidates/{candidate_id}/submittal`), from a client job
   order's match. Checks the candidate and job (BS5's `check_can_apply`) and the duplicate
   guard (same candidate and client within the agency's window), then builds the pack in the
   request and times it:
   - the resume: BS4's approved tailored resume for the job, else the base resume reordered
     (no rewording); every line stripped of emails, phone numbers and links (`content.py`);
   - the write-up (`writeup.py`): fit lines, skills vs requirements, rate, availability,
     work authorization and the pre-screen's score, highlights and red flags.
   Making it again rebuilds the pack and clears any approval.
2. **Review** in `/submittals` (web): preview, edit the write-up (`PATCH`), download the
   resume (DOCX or PDF).
3. **Approve** (owners, admins, or the job's own recruiter):
   - `email`: BS5's `sending.queue_email(approved_submittal=True)` queues it from the
     approver's mailbox; the task attaches the pack's PDF (`prepared.submittal_file`), sends,
     and `mark_applied()` moves it to `applied` ("sent");
   - `download`: `mark_applied(via=portal)` at once, for a portal or VMS upload.
   `mark_applied()` stores `time_to_submit_seconds` (job received to sent).
4. **Reject**: withdrawn with the reason; it never reached the client, so it doesn't count as
   a duplicate.
5. **Track**: `POST /submittals/{id}/status` with client names, mapped onto BS6's stages:
   `sent` (applied), `client_reviewing` (vendor_ack), `interview`, `rejected`, `placed`.

## Endpoints (under `/api/v1`)

| Method | Path | What |
|---|---|---|
| POST | `/jobs/{job_id}/candidates/{candidate_id}/submittal` | `{rate_submitted?, rate_unit?}` → 201, the submittal with its email draft. 400 for a vendor requirement or no parsed resume; 409 for a duplicate or one already sent |
| GET | `/submittals` | `status` = `pending` (default), `sent` or `all`; `limit`, `offset` → `{items, total, pending}` |
| GET | `/submittals/{id}` | One, with `email_draft` while pending and `can_approve` |
| PATCH | `/submittals/{id}` | `{fit?, rate?, availability?, work_auth?}`; new fit wording must trace to the resume or screen (400 says which line and why). Clears the approval |
| POST | `/submittals/{id}/approve` | `{delivery: email, to, cc?, subject, body}` or `{delivery: download}` |
| POST | `/submittals/{id}/reject` | `{reason}` |
| POST | `/submittals/{id}/status` | `{status, note?}` after it was sent |
| GET | `/submittals/{id}/resume?format=pdf\|docx` | The client-ready resume |
| GET, PATCH | `/submittals/settings` | `{duplicate_window_days}` (1-365, default 30); PATCH is for owners and admins |

## Rules it keeps

- **Nothing invented.** Only the fit lines are AI-written, and each must cite its sources and
  pass BS4's `trace.check()`; refused lines are kept in `blocked` for the approver. Every
  other part is read from the data, and an unknown value is left out. Without an API key the
  fit lines come from the data (`mode: rules`).
- **The model never sees who the candidate is.** It reads the job, the resume as numbered
  pieces and the screen highlights, each line scrubbed by matching's `scrub` (name, contact
  details, pronouns, family status, age). No rate, visa or location.
- **The agency owns the relationship.** The client-facing resume has no candidate email,
  phone or links; the presenter in its footer is the approver.
- **Red flags stay inside.** The client reads an allowlist of positive screen facts
  (`screening.client_highlights`); red flags, sponsorship needs, the rate ask and thin skills
  are shown to the approver only.
- **Approval is the only way out.** `mark_applied()` refuses a pending submittal unless the
  approval sends it; approving and the send task re-check the candidate and job.

## Files

- `service.py`: make, list, edit, approve, reject, status, settings.
- `content.py`: the resume content and contact stripping.
- `writeup.py`: the write-up; the AI fit lines and their grounding check.
- `screening.py`: the latest completed pre-screen and its client-safe highlights.
- `client_email.py`: the client email draft.
- `export.py`: DOCX/PDF in BS4's template; the approved PDF for BS5's send task.
- `agency_settings.py`: `agencies.settings["submittal"]`.
- Prompt: `app/ai/prompts/submittal_writeup.md`. Eval: `make eval-submittal`.
