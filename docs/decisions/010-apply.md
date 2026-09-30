# 010: Applying: confirm, don't assume; email from the recruiter's mailbox; a token-scoped extension (BS5)

**Status:** accepted (BS5, 2026-09-29).

## Decisions

### "Ready" until it really went out

Apply prepares a submission ("ready"). It becomes "applied" only on proof that the profile left
the agency:
- the recruiter confirms "Applied? Yes" after applying on the site;
- the vendor email is sent;
- the extension reports the recruiter clicked the site's Submit.

We can't see a third-party site's Submit, so we never assume it happened. This keeps rule 18
honest. A ready submission that nobody sent doesn't block another vendor, and a withdrawn one
blocks only if it went out first.

### Rule 18 is a locked check, not a unique index

A unique index on `(candidate, end_client_key)` would block forever. BS4's checklist may look
back a limited number of days, and a withdrawn-before-sending submission shouldn't count. So
`find_duplicate()` runs on every path that sends, under `SELECT … FOR UPDATE` on the
candidate row, and BS4 calls the same function. The only unique index is one live submission
per consultant and requirement.

End clients are compared through `normalize.company_key`, after dropping "The" and legal forms.
Vendors often write "Confidential" instead of the client; such a submission is still caught
through BS2's dedupe group when it's the same role.

### Vendor email over SMTP with the recruiter's own credentials

The plan says "sent from the recruiter's mailbox":
- **SMTP now.** It works with Gmail and Google Workspace (an app password), Zoho and most
  hosted mail today, with no OAuth app to register. It matches BS1, which reads vendor
  inboxes over IMAP with an app password.
- **OAuth later.** Microsoft 365 is retiring password sign-in for SMTP, and Gmail API sending
  keeps the email in the Sent folder. Both need an OAuth app registration from the agency.
  They can be added as more mailbox providers behind the same `mailboxes` service.
- **Sending is a task (rule 5).** It re-checks readiness and rule 18 under the lock, sends,
  and marks the submission applied in one transaction.
- **Retries.** A temporary failure is retried with the same Message-ID, so a rare double
  delivery threads as one email.

### The extension signs in with its own token, through the portal

- **Why not the session cookie.** The session is an httpOnly cookie on the portal's origin. An
  extension can't use it cleanly, and a copied JWT would work on every endpoint.
- **A scoped token.** Each extension gets an `spx_` token, made on Settings → Chrome extension
  and handed over with `chrome.runtime.sendMessage` (the portal is in `externally_connectable`).
  If the handoff fails, the token is shown once to paste.
  - It works only on `/extension/*`.
  - It's stored as a SHA-256 hash and found through a SECURITY DEFINER lookup (rule 1).
  - It lasts 90 days and can be revoked.
- **Through the portal.** The extension calls `<portal>/api/v1` (the Next.js proxy), so
  `PORTAL_ORIGINS` is its only host permission and the API origin stays private.
- **No auto-submit (rule 15).** There's no code that submits. A static scan and a runtime
  test enforce it.

### Bench status is left to the recruiter

Applying doesn't move a consultant's bench status to "submitted". BS3 matches only consultants
who are `on_bench` or `marketing`, and a consultant is usually marketed to many requirements at
once. Changing the status on every application would take them out of matching after the
first one. A recruiter can change the status on the bench page. The consultant picker offers
everyone on the bench except those who are paused or placed.

## Consequences

- Where to apply comes from BS2's `apply_method` and `posting_url`. Links from outside are used
  only if they're http(s).
- Until BS4 is merged, Apply has no checklist and sends the consultant's own resume. The seam in
  `submissions/prepared.py` switches over by itself once BS4 is there.
- The extension is tested against fixture pages shaped like Dice and Greenhouse. Live sites
  change, so a manual check on each release is part of the process (apps/extension/README.md).
