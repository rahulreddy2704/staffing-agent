# 016: Submittals extend BS5's submissions; nothing reaches a client unapproved (C6)

**Status:** accepted (C6, 2026-10-03).

## Decisions

### A submittal is a submission with a pack, not a parallel table

C6 adds a `pending_approval` status and a `submittal_packs` row (one per submission) instead of
its own submittal table.
- Rule 18's check, the vendor-email sender (mailbox, Message-ID, retries) and BS6's status
  tracking, milestones and funnel all apply unchanged.
- The client-facing names map onto BS6's stages: `applied` is "sent", `vendor_ack` is
  "client reviewing", then `interview`, `rejected`, `placed`. No new status values beyond
  `pending_approval`.
- Submittals are for client job orders only; a vendor requirement keeps BS5's Apply.

### Approval gates every way out

A pack waits in `pending_approval` until an owner, an admin or the job's own recruiter
approves it. Approving either queues the client email (from the approver's mailbox, BS5's
sender, which marks it sent when the email is out) or marks it sent for a portal/VMS upload.
Any edit clears the approval; rejecting withdraws it, so it never counts as a duplicate.
- Approving sends back the pack's `version` (a fingerprint of the resume and write-up) the
  approver reviewed; a pack changed since is refused (409). Making a submittal that's
  already waiting returns it unchanged; `remake` rebuilds it and keeps the approver's edits.
- Withdrawing a waiting submittal through BS5 needs the same role as rejecting it.
- The client PDF is rendered at approval, and a failure in the send task fails the email
  instead of leaving it queued.
- `mark_applied()` refuses a `pending_approval` submission unless the caller is the approval
  itself (the download approval, or the send task of an approved email), so BS5's "Applied?
  Yes" and the Chrome extension can't send one.
- Approving, and the send task right before the email goes, check the candidate and job
  again (BS5's `check_can_apply`): not do-not-use or placed, job still active and not expired.
- No right-to-represent gate. BS4's RTR record and readiness checks belong to C2C
  requirements, where several vendors can submit the same consultant. A client job order is
  the agency's own: the candidate replied to its outreach, and the C5 screen asks for the
  right to represent; a refusal shows the approver a red flag, and the approver decides.

### The duplicate guard is rule 18 with a window

The client is matched by record as well as by name: any job order of the same agency client
counts, and a placeholder end client ("Confidential") falls back to the client's name.

The same candidate can't go to the same client (end client, or the client company's name)
within the agency's window (`agencies.settings["submittal"]`, default 30 days). The window is
stored on the submission, so every send path (create, queue, the send task, `mark_applied`)
checks the same look-back. BS5's own submissions keep the unlimited look-back.

### Nothing is invented

- The resume is BS4's approved tailored resume for the job, or the base resume reordered
  (BS4's rules mode): reformatting only. Emails, phone numbers, profile links and their
  labels are stripped from every line.
- Skills table, rate, availability, work authorization and screening come straight from the
  data; an unknown value is left out.
- Only the "why they fit" lines are written by Claude. It reads the scrubbed job, resume
  pieces and screen highlights (no name, contact details or protected attributes), cites a
  source for each line, and every line goes through BS4's `trace.check()`. A recruiter's new
  wording is traced against the whole resume. Without a key, the lines come from the data.
- The client reads only an allowlist of positive screen facts, built from the answers:
  interest and start date, work authorization, no sponsorship needed, fine with the location,
  and skills rated "solid" or "some". Red flags, sponsorship needs, the rate ask and thin
  skills stay with the approver (who can still write them into the editable email).
- Contact stripping also covers bare personal domains, @handles, ZIP codes and labelled
  personal details (address, date of birth, nationality, marital status); "Personal
  Information" and "Declaration" sections are never read as role bullets.

### Time to submit is stored when it goes out

`mark_applied()` stores `time_to_submit_seconds` (`job.received_at` to `applied_at`) for
every submission, so C7 reads it without recomputing.
