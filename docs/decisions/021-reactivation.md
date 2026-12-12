# 021: Candidate database reactivation (C10)

**Status:** Accepted (as built)
**Date:** not recorded
**Deciders:** not recorded

## Context

Recruiters want to ask old candidates, in batches, whether they are open to roles again. The
campaign reuses matching eligibility and the consent-enforcing outbox, and a candidate's answer
changes the candidate record only through an audited path.

## Decision

Code: `apps/api/app/modules/reactivation/` (`models.py`, `service.py`, `router.py`,
`public.py`, `schemas.py`); migration `apps/api/migrations/versions/0021_reactivation.py`.

- **Campaigns.** A recruiter creates a campaign (name, `months` 1 to 60, up to 50 active client
  job orders, `channel_mode` auto/sms/email, `batch_size` 1 to 50). `preview` lists the next
  batch of candidates who fit one of those jobs (`matching.filters.eligible`, a match that is
  not rejected, last contact older than `months`, no earlier recipient in this campaign, not
  snoozed).
- **Send.** `POST .../send` takes explicit candidate ids (max batch). It locks the campaign
  and the candidates, re-runs the fit check, and refuses with 409 if the selection changed.
  Each message goes through `outreach.compliance.check()` and `outreach.sending.queue()`, so
  consent, opt-outs, limits and quiet hours apply as for any outreach. One `Recipient` row per
  candidate holds a 32-hex `token` and a 30-day `expires_at`.
- **Candidate link.** The message points at `{web_app_url}/a/{token}`. The public GET and
  POST `/availability/{token}` are unauthenticated. The token is resolved with the
  SECURITY DEFINER function `lookup_reactivation_link` (`cross_tenant_lookup`), then the work
  runs in `tenant_session(agency_id)`. The response is limited to agency name, expiry and
  answer; no profile data is returned.
- **Answers.** `open` updates `availability` (default "Open to roles") and optionally the rate
  and unit. `not_looking` sets `availability` and `snoozed_until` = now + 90 days. `opted_out`
  suppresses every phone and email on the candidate (`compliance.suppress`, reason
  UNSUBSCRIBE) and sets `sms_opt_in` false and `email_opt_out` true. An answer is accepted once;
  repeats with the same value return the saved state; a different answer returns 409, except
  opt-out, which is always honoured, including after expiry.
- **Audit.** Each changed profile field writes a `reactivation_changes` row (old and new
  value, source `link`, status `applied`) and logs `reactivation_change.applied`. The candidate
  logs `candidate.reactivation_updated`. The recipient logs `reactivation_recipient.answered`.
- **Pages.** Recruiter: `apps/web/app/(app)/reactivation/page.tsx`; candidate:
  `apps/web/app/a/[token]/page.tsx`. Recruiter routes depend on `recruitment_only` (ADR 017).

## Consequences

- Consent and opt-out rules are shared with outreach; the module has no sending path of its own.
- Tenancy: recruiter routes use `Tenant`; the public path uses the one lookup function, then a tenant session.
- The `pending`, `accepted`, `dismissed` change states and the `reply_rules`, `reply_ai`, `recruiter`
  sources exist but nothing writes them (grep of `apps/api/app`).

### Open items (confirmed from the code)

- **Reply attribution is incomplete.** `outreach.sending.last_job()` returns no job when the latest
  outbound message belongs to a reactivation recipient, so such replies are stored with `job_id` None.
- **Replies do not update recipients.** `reactivation_recipients.replied_at` is never written, and
  inbound replies never change `response`.
- **No recruiter review of changes.** No endpoint accepts or dismisses a change.
- Tests: `apps/api/tests/modules/reactivation/test_campaigns.py`; none cover the reply path.
