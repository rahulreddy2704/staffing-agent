# submissions module (BS5)

Applying a bench consultant to a requirement, and each submission's status afterwards. BS6's
tracker and dashboard build on this table.

## Flow

1. **Apply** prepares a `ready` submission. It records the end client, vendor contact, rate
   and RTR the recruiter confirmed (the requirement's values by default). It answers with:
   - where to apply (`target`: `Apply on Dice`, `Email vendor` or `Record application`);
   - the resume to send;
   - a vendor email draft;
   - BS4's verification, when BS4 is there.
2. The recruiter applies:
   - **Portal:** the posting opens in a new tab and the resume downloads. They apply on the
     site, then confirm **Applied? Yes** (`POST /submissions/{id}/applied`).
   - **Email:** they edit the draft and send it from their own mailbox
     (`POST /submissions/{id}/email`). A Celery task sends it, then marks the submission
     applied.
   - **Chrome extension:** it fills the site's form. The recruiter submits, then clicks
     **I submitted it** (`extension` module).
3. After that, status moves go through `service.set_status()` (BS6's board): `vendor_ack`,
   `interview`, `rejected`, `placed`. Withdrawing (`/withdraw`) is final.

## Endpoints (under `/api/v1`)

| Method | Path | What |
|---|---|---|
| POST | `/jobs/{job_id}/candidates/{candidate_id}/apply` | `{end_client?, vendor_contact_email?, rate_submitted?, rate_unit?, rtr_confirmed, note?}`. Returns `{submission, target, resume, email_draft, readiness}`. It creates the ready submission or refreshes it. Returns 409 for a duplicate end client or an already-applied requirement, and 400 when BS4's checks failed |
| GET | `/jobs/{job_id}/submissions` | Every submission for a requirement, newest change first |
| GET | `/candidates/{candidate_id}/submissions` | A consultant's submissions |
| GET | `/submissions/{id}` | One, with its latest vendor email |
| GET | `/submissions/{id}/trust` | The trust trail: who sent it (`sent_by`, `via`, `sent_at`), `source`, `verification` and `duplicate_check` as recorded at the send, and the activity. Read from the audit log (`trust.py`); a send from before these were recorded says so |
| GET | `/submissions/{id}/resume` | The file it sends: BS4's approved tailored resume (DOCX), else the consultant's own |
| POST | `/submissions/{id}/applied` | "Applied? Yes". Checks rule 18 and is idempotent |
| POST | `/submissions/{id}/email` | `{to, cc?, subject, body}`. Returns 202; the email is queued and sent from the recruiter's mailbox |
| POST | `/submissions/{id}/withdraw` | `{reason}` |
| POST | `/submissions/{id}/status` | `{status, note?}`, a tracker move after it went out |
| GET | `/submissions` | The board (BS6): `status`, `recruiter` (`me` or a user id), `candidate_id`, `vendor_id`, `q`, `follow_up`, `limit`, `offset` → `{items, total, counts, follow_ups_due}`; each item has its vendor and `follow_up_due` |
| GET | `/submissions/export.csv` | The same filters, as CSV (formula cells neutralized) |
| POST | `/submissions/{id}/follow-up` | `{note?}`: the recruiter nudged the vendor; the 48-hour clock restarts. Only while `applied` |

## Rules it keeps

- **Rule 18.** `duplicates.find_duplicate()` looks for a submission of the consultant that went
  out to the same end client (by `end_client_key`), or for the same role (this job, or
  another vendor's posting in BS2's dedupe group).
  - A `ready` submission doesn't count. A withdrawn one counts only if it went out first.
  - It's checked under `SELECT … FOR UPDATE` on the candidate: at Apply, at "Applied? Yes",
    when an email is queued, again in the send task, and when the extension confirms.
- **Nothing invented (rule 6).** The email draft uses only the consultant's stored details.
  An unknown line (rate, visa, availability) is left out. Skills are the consultant's own
  that the requirement asks for.
- **Only http(s) links.** A posting URL from outside is dropped unless it's http(s)
  (`requirement.safe_url`).
- **Rule 8** is about emailing the candidate. Vendor emails go to the vendor, so the
  candidate's `email_opt_out` doesn't apply here.

## Seams

- **BS4:** `prepared.py` lazily imports `preparation.readiness.apply_readiness` and
  `preparation.export.render_tailored_resume`. Without BS4, readiness is `None` and the
  consultant's own resume is sent. Tests patch this seam, so they don't depend on BS4.
- **BS6 (built):** `set_status()` stamps the milestones `vendor_responded_at`, `interviewed_at`
  and `placed_at` the first time each stage is reached; a move back along applied → vendor
  replied → interview → placed is a correction and clears the later ones. Each send or move
  refreshes the vendor's `response_rate` (`stats.py`, under a lock on the vendor). "No vendor
  reply in 48 hours" (`board.py`) is a submission still `applied` whose latest status change
  or follow-up is over 48 hours old. Before BS6 it read `status_changed_at` and the
  `submission.applied` / `submission.status_changed` activities (with `from` and `to`). "No
  vendor reply in 48 hours" is `status = 'applied' AND applied_at < now() - 48h`.

## Files

- `service.py`: apply, mark applied, status changes and lists.
- `sending.py`: queue and send vendor emails (the task body).
- `duplicates.py`: rule 18.
- `requirement.py`: where to apply, and which postings are the same role.
- `emails.py`: the draft.
- `prepared.py`: the BS4 seam.
- `tasks.py`: `submissions.send_vendor_email`.
