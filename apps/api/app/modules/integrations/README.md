# integrations module

Infrastructure: the only place (with `ai/`) where code talks to outside vendors. Each provider is a
small interface (a `Protocol`, or a plain client class), most with a console default, and a `get_*()`
factory picks the implementation from settings. Tests swap in fakes at the factory.

Rule 4 (CLAUDE.md): no direct vendor calls outside `integrations/` or `ai/`.
Rule 16: vendor sources are adapters in `modules/sources/adapters/` behind `SourceAdapter`; those
adapters call the clients here (`dice.py` uses `job_data`, `email_inbox.py` uses `imap_mailbox`,
`public_site.py` uses `public_fetch`, `boards.py` uses `inbound_email`).

## Providers and factories

| File | Interface / class | Default and options | Selected by |
|---|---|---|---|
| `email_sender.py` | `EmailSender`; `ConsoleEmailSender`, `SendGridEmailSender` | console | `EMAIL_BACKEND` (`console`, `sendgrid`); sendgrid needs `SENDGRID_API_KEY` |
| `sms_sender.py` | `SmsSender`; `ConsoleSmsSender`, `TwilioSmsSender` | console | `SMS_BACKEND` (`console`, `twilio`); twilio needs `TWILIO_ACCOUNT_SID` and auth token |
| `file_storage.py` | `FileStorage`; `LocalFileStorage`, `S3FileStorage` | local, `var/storage` | `STORAGE_BACKEND` (`local`, `s3`); `STORAGE_LOCAL_DIR`, `S3_*` |
| `virus_scan.py` | `Scanner`; `ClamdScanner`, `_NoScanner` | none in development | `CLAMAV_HOST` / `CLAMAV_PORT` / timeout; otherwise error outside development |
| `billing_provider.py` | `BillingProvider`; `StripeBillingProvider` | `None` when unset | `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_*` |
| `smtp_sender.py` | `get_smtp_transport()` returns `SmtplibTransport` | n/a | per-mailbox settings (mailboxes module) |
| `imap_mailbox.py` | `Mailbox`; `ImapMailbox`; `connect()` | n/a | per-mailbox settings; host checked by `check_public_host` |
| `job_data.py` | `ApifyClient`, `TheirStackClient` (`apify()`, `theirstack()`) | n/a | token per call; Dice/Apify limited by `APIFY_DICE_ALLOWED_AGENCY_IDS` |
| `public_fetch.py` | `PoliteSession`, `SiteRefused` | n/a | public host check (no private addresses) |
| `inbound_email.py` | `parse_sendgrid()`, `html_to_text()` | n/a | SendGrid inbound webhook |
| `inbound_sms.py` | `parse_inbound()`, `parse_status()`, `valid_signature()` | n/a | Twilio webhooks (signature checked) |
| `errors.py` | `IntegrationError` and subclasses | n/a | shared error types for the above |

Importers (any file under `modules/` that imports `modules.integrations`): analytics, auth, bench,
billing, branding, candidates, jobs, mailboxes, outreach, requirements, scheduling, sources, submissions.
`billing_provider` is imported by `billing/`; `virus_scan` by `candidates/resumes.py`.

## Tables, endpoints, tasks

None. No routes and no Celery tasks live here; callers own them.

## Activities

None logged here; callers log.

## Open gaps (confirmed in code)

- `modules/scheduling/` calls Google and Microsoft directly with `httpx` (`oauth.py`, `connections.py`,
  `providers/google.py`, `providers/microsoft.py`, `providers/rest.py`). That breaks rule 4. Moving those
  calls here is the fix; not done.
- The virus scanner is used only for resumes, not for branding logos.
- SendGrid, Twilio, Stripe, S3, ClamAV and IMAP/SMTP paths: live behaviour unverified here (no credentials in this review).
