# vendor_contacts module

The vendor step before Apply on an external (vendor-posted) requirement: the recruiter emails the
vendor from their own mailbox, records the reply, then confirms the role is still open. Apply
stays locked until the role is confirmed open. The app sends nothing.

## Endpoints (under `/api/v1`, signed in; the job must be an external requirement, else 404)

| Method | Path | What |
|---|---|---|
| GET | `/requirements/{job_id}/vendor-contact` | Current state, vendor name and email, the template to copy, `apply_unlocked` |
| POST | `/requirements/{job_id}/vendor-contact/emailed` | `{subject, body}` of the message the recruiter sent. Needs a vendor email on the job (otherwise `DomainError`) |
| POST | `/requirements/{job_id}/vendor-contact/replied` | `{note}` with the vendor's reply. Needs status `emailed` |
| POST | `/requirements/{job_id}/vendor-contact/confirm` | Confirms the role is open. Needs status `replied` |

## Status flow

`not_contacted` → `emailed` → `replied` → `confirmed_open`. Only forward, with one exception: `emailed`
can be re-recorded (the sent subject and body are overwritten).

## Tables

- `vendor_contacts` (one row per job, created on the first locked write)

## Celery, settings, env

No tasks, no beat entries, no env vars. The template uses the job's `vendor_contact_name`, `title`,
`city`, `remote_type` and `end_client`; `vendor_contact_email` is only required to record "emailed".

## Activities

- `vendor_contact.emailed`
- `vendor_contact.replied`
- `vendor_contact.confirmed` (sets `confirmed_by_user_id`)

Metadata: `job_id` and `status`.

## Rules it keeps

- Apply is gated in `modules/submissions/service.py` (`vendor_contacts.apply_unlocked`) for external requirements.
- Row locks (`with_for_update`) on each write; status checks are inside the lock.

## Open gaps (confirmed in code)

- No endpoint resets or cancels the vendor step; a confirmed role cannot be re-locked.
- A recorded reply cannot be edited, and `confirm` cannot be undone.
- Re-recording "emailed" overwrites the earlier sent subject and body; the activity log keeps the event, not the old text.
