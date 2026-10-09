# 017: A Recruitment switch and a bench_sales role (BS7)

**Status:** accepted (2026-10-09).

## Why

The product is bench-first for now: the bench sales team works C2C requirements, and the
IT-recruiting side (client job orders, outreach, inbox, pre-screen, submittals) is parked until
the bench flow is settled. Hiding menu links isn't enough, so the API closes it too.

## Decisions

- **One agency setting, `recruitment_enabled`, in `agencies.settings`.** Missing means on, so
  agencies made before the switch keep working. Signup writes
  `NEW_AGENCY_RECRUITMENT_ENABLED` (default off; tests set it on). Owners and admins flip it in
  Settings → Team.
- **Gate by function, not by URL prefix.** Bench Sales shares `/jobs/{id}/...` and
  `/matches/{id}` with recruiting, because a requirement is a job order of another kind.
  Routes that only serve recruiting use `recruitment_only`; shared ones use `in_job_scope` /
  `in_match_scope`, which ask for Recruitment only when the job is a client's job order.
- **`bench_sales` role:** blocked from the same routes even when Recruitment is on; not an
  admin. It sees every consultant and submission (data scope is not restricted by marketing
  owner yet). Roles are CHECK-constrained, so migration 0017 widens them.
- **Held, not dropped.** With the switch off, send/classify/pre-screen tasks do nothing, and
  `lookup_outreach_due` skips the agency (otherwise its held rows would fill the batch and
  starve others). Messages that were queued go out, still under quiet hours and opt-outs, when
  Recruitment is switched back on.
- **Left open on purpose:** the Twilio and SendGrid webhooks, `/unsubscribe/{token}` and the
  candidate's `/screens/{token}` page. A candidate can always opt out or finish a screen they
  were sent, and STOP is still recorded. Emailed job orders are ignored while off.

## Known limits (accepted)

- **Held messages can be stale.** A text queued just before the switch went off is sent, when it
  comes back on, under the quiet-hours and opt-out checks of that moment; a `reply`-kind
  message skips the consent check, as it did before. Owners should clear what they don't want
  sent before switching back.
- **Approved submittal emails already queued still send** (`submissions.send_vendor_email` is
  not gated), and replies are still read (the classify task is open on purpose, so an opt-out
  written in words is recorded while the switch is off).
- **`/clients` and `/activities` stay open.** Client names and recent activity of job orders are
  visible to the bench_sales role; filtering the feed by role is a follow-up (precedent:
  `ADMIN_ONLY_ENTITY_TYPES`).
- A bench sales user gets 403 for a client job order that exists and 404 for one that doesn't,
  inside their own agency.
- `tests/modules/auth/test_recruitment_routes.py` fails when a route of the recruiting modules
  is added without a gate or an entry in its open-on-purpose list.

## Also scoped by job kind (found in review)

Submissions (apply, a job's submissions, `/submissions/{id}*`, the board, CSV export and a
consultant's submissions), preparation (tailoring, verification, RTR) and hotlists show or act
on requirements only for a user without Recruitment; client submittals and client jobs stay
with recruiting. Pre-screens are not offered while the switch is off.

## Not decided (needs the bench team)

- Whether a bench sales user sees all consultants and submissions or only their own.
- Consultant outreach for a requirement (send the JD, ask about location, work type and pay)
  is not built; it will reuse outreach and pre-screen under the bench switch, not this one.
- The IT recruiter role: a recruiter still sees everything.
