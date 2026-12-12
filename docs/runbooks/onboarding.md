# Runbook: onboard a new agency

**When:** a staffing agency signs up for the bench pilot. **Who:** the on-call engineer for the
first deploy, then the agency's owner. **Time:** about 45 minutes, not counting DNS.

## Before you start

- Production runs per the README "Production" section: one Linux VM with
  `docker-compose.prod.yml`, managed Postgres 16 with pgvector, managed Redis, S3 or R2.
- `.env` exists on the VM (from `config/production.env.template`, `chmod 600`). The API refuses
  to start while a required setting is missing or unsafe. Its `SECRET_KEY` and
  `SECRETS_ENCRYPTION_KEY` are random values of 32+ characters.
- Legal pages (`/privacy`, `/terms`) are draft templates. Counsel must replace them before the
  first agency is invited.

## Steps

1. **Check the platform is healthy.** `https://<DOMAIN>/api/v1/health/ready` returns OK (it checks
   the database and Redis).
2. **Create the agency's owner account** at `https://<DOMAIN>/signup`, with `SIGNUP_CODE` from
   `.env`. Give the code to the agency owner out of band, not by email or chat.
3. **Connect the owner's mailbox** (Settings, Mailbox; `PUT /api/v1/me/mailbox`). Use the mailbox's
   SMTP host, port and security, and an app password. Press **Test connection** before you rely on it.
   Vendor emails go from each recruiter's own mailbox, so every sender connects their own.
4. **Invite the team** (Settings, Team). Roles are owner, admin, recruiter and bench_sales
   (bench only: no jobs, outreach, inbox or submittals). Give admin only to people who manage
   sources, billing or other people.
5. **Add requirement sources** (Settings, Requirement sources). Start with one email source (a
   vendor inbox) and one job board. Press **Test connection**, then **Run now**, and check the
   run shows a success before you schedule it. The button doesn't block **Run now** if the test
   hasn't passed, so press the test first every time.
6. **Load the bench.** Add consultants on the Candidates page, or import them. Mark each one on
   the bench, and check the work authorization and tax terms. Matching uses the work
   authorization as a hard filter for roles that restrict it. A blank authorization is not a block:
   the consultant still appears, flagged "Visa not on file" to confirm, so fill it in before the
   first match run.
7. **Check the Setup status card** on the dashboard (also Settings, Setup). Every item should
   be done before the agency's first live send.
8. **Point the inbound webhooks** at these URLs, each with its secret in the path:
   - SendGrid Inbound Parse: `https://<DOMAIN>/api/v1/inbound/email/<INBOUND_WEBHOOK_SECRET>`
   - Twilio incoming texts: `https://<DOMAIN>/api/v1/inbound/sms/<INBOUND_SMS_SECRET>`
   - Twilio delivery updates: `https://<DOMAIN>/api/v1/inbound/sms-status/<INBOUND_SMS_SECRET>`
   Use the secrets from `.env` and don't write them into a ticket. A request with a wrong secret
   is refused.

## Verify

- Paste a test requirement on the Requirements page, apply one bench consultant to it, and send
  the vendor email to an address you control. Confirm it arrives, the attachment opens, and the
  submission's **Trust trail** shows the sender, the source, the verification result and the
  duplicate check.
- Confirm a second apply of the same consultant to the same end client is refused.

## If it goes wrong

- API won't start: read the startup error. It names the setting that is missing or unsafe.
- Test mailbox fails: check the host, port and security pair, and that the password is an app
  password. The error text is shown on the mailbox page.
- Source test fails: see [source recovery](source-recovery.md).
- Anything that sends or changes an agency's data without a person clicking is a stop-the-line
  issue. Disable the agency's sources, tell the owner, and raise it with the engineering lead.
