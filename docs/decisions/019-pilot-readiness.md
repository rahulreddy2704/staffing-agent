# 019: Pilot readiness: invite-only sign-up, account upkeep, data-subject requests, one-VM deploy

**Status:** accepted (R1, 2026-10-04).

## Decisions

- **Invite-only by configuration.** Production refuses to start without `SIGNUP_CODE` (16+
  characters), so a public deployment never has open sign-up. Invites stay the way teammates
  join. Production also refuses `SMS_BACKEND=console` and `EMAIL_BACKEND=sendgrid` without a key.
- **Rate limiting in process.** The app has no Redis client of its own; a fixed one-minute
  window per IP in memory covers login and sign-up for a single API process. Moving to Redis is
  the step if the API ever runs several processes.
- **Reset links reuse the invite token scheme** (HMAC of id + nonce, hash stored, rotated by a
  new nonce) in their own `password_resets` table. They are shown to the admin, never emailed,
  so there's no email-based account takeover path; only owners act on owners.
- **Delete vs anonymise.** Delete removes the candidate and everything that hangs off them, but
  is refused once a submission left the agency: that record is the agency's too, so the admin
  anonymises instead (identity, contact, skills and resume files go; the row stays).
  `contact_suppressions` always survive so STOP keeps working. CSV import files and activity rows
  (ids only) are not touched.
- **Consent evidence on the candidate row** (source, time, who) rather than a consent log
  table: the pilot needs to show where each opt-in came from, and the activity log already
  records the history.
- **One VM, managed data stores.** Caddy for certificates, compose for processes, a one-shot
  migrate service with the owner URL; the API and workers never get the owner URL. Backups are
  `pg_dump | gzip` from the host through a Postgres container.
- **Legal pages are drafts.** `/privacy` and `/terms` describe what the app actually does and
  carry a visible "DRAFT TEMPLATE" banner until counsel replaces them.
