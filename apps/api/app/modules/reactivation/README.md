# reactivation module (C10)

Asks past candidates "are you open to roles?" in batches, and records the answer. Built on
matching eligibility and the outreach outbox. Decision record: `docs/decisions/021-reactivation.md`.

## Endpoints (under `/api/v1`)

| Method | Path | Auth | What |
|---|---|---|---|
| GET | `/reactivation/campaigns` | recruiter (Recruitment on) | Latest 100 campaigns |
| POST | `/reactivation/campaigns` | recruiter | Create a draft `{name, months, job_ids, channel_mode, batch_size}`. Jobs must be active client job orders |
| GET | `/reactivation/campaigns/{campaign_id}` | recruiter | Campaign with recipients and placement count |
| GET | `/reactivation/campaigns/{campaign_id}/preview` | recruiter | Next batch that would be sent (no side effects) |
| POST | `/reactivation/campaigns/{campaign_id}/send` | recruiter | `{candidate_ids}` (max 50). Queues messages; 409 if the selection changed or consent/limits changed |
| POST | `/reactivation/campaigns/{campaign_id}/close` | recruiter | Close a campaign (no further sends) |
| GET | `/availability/{token}` | public | Agency name, expiry, current answer |
| POST | `/availability/{token}` | public | `{response: open / not_looking / opted_out, availability?, rate_expectation?, rate_unit?}` |

The two public routes are listed in `tests/test_app.py` `PUBLIC_ENDPOINTS` (CLAUDE.md rule 13).

## Tables

- `reactivation_campaigns`
- `reactivation_recipients` (one per candidate per campaign; holds the token, channel, fit jobs, response)
- `reactivation_changes` (profile fields a candidate changed through the link)

## Celery and beat

None. Sends are synchronous and only queue outreach messages; delivery is done by the outreach
dispatcher (`outreach.dispatch_due`, beat every 60 s).

## Settings and env

- `WEB_APP_URL` (candidate link base, `settings.web_app_url`)
- Recruitment on/off (`recruitment_only`, `recruitment_enabled`)
- Campaign fields: `months`, `batch_size`, `channel_mode`
- Fixed in code: link expiry 30 days, snooze 90 days

## Activities

- `reactivation_campaign.created`, `reactivation_campaign.sent` (metadata `queued`), `reactivation_campaign.closed`
- `reactivation_recipient.created`, `reactivation_recipient.opened`, `reactivation_recipient.answered`
- `reactivation_change.applied`
- `candidate.reactivation_updated`

## Rules it keeps

- Consent, opt-outs and limits: `outreach.compliance.check()` before queueing, and `sending.queue()`.
- Opt-out from the link suppresses all addresses and sets the candidate's opt-in and opt-out flags.
- Tenancy: recruiter routes use `Tenant`; the public token lookup uses `lookup_reactivation_link`
  (SECURITY DEFINER), then `tenant_session`.
- The public response exposes no candidate data.

## Open gaps (confirmed in code)

- Inbound replies to campaign messages are stored with no job (`outreach.sending.last_job` returns None).
- `replied_at` is never set; SMS and email replies never change `response`.
- `pending`, `accepted`, `dismissed` change states and the `reply_rules`, `reply_ai`, `recruiter` sources are never written; no accept/dismiss endpoint.
