# Runbook: rotate a key or secret

**When:** on a schedule (at least yearly, and at once after a suspected leak or a staff change
with access to `.env`). **Who:** the engineer on call, with a second person watching. Never paste a
value into chat, a ticket or a commit.

## What each secret does

| Setting | Used for | What changes when it changes |
|---|---|---|
| `SECRET_KEY` | Signs login sessions (JWT), email and reset links, extension tokens and calendar OAuth state | Everyone is signed out. Pending invite, reset and OAuth links stop working. Ask people to sign in again |
| `SECRETS_ENCRYPTION_KEY` | Encrypts source passwords and API keys (`app/core/secrets.py`) | Saved source credentials can't be read. Each one must be re-entered on its source |
| `SIGNUP_CODE` | Lets a new agency's owner sign up | Nothing else changes. Share the new code only with people who should sign up |
| `DATABASE_URL`, `DATABASE_ADMIN_URL` | App role and owner role for Postgres | Services restart on the new value. The app role never gets the owner URL |
| `ANTHROPIC_API_KEY`, `VOYAGE_API_KEY` | Resume parsing, matching ranks, embeddings | Calls use the new key from the next restart |
| `SENDGRID_API_KEY`, `TWILIO_AUTH_TOKEN` | Email and SMS delivery | Sends fail until the new key is in place. Revoke the old key only after a test send works |
| `INBOUND_WEBHOOK_SECRET`, `INBOUND_SMS_SECRET` | The secret is part of the webhook URL path (email Inbound Parse; Twilio incoming and status) | Inbound mail and texts are refused until the provider's URL is updated. Change the URL in SendGrid and Twilio in the same window |
| `S3_*` | File storage | Restart services. Confirm a resume downloads afterwards |

## Important: `SECRETS_ENCRYPTION_KEY` falls back to `SECRET_KEY`

If `SECRETS_ENCRYPTION_KEY` is unset, the app uses `SECRET_KEY` to encrypt source credentials.
So **rotating `SECRET_KEY` alone also breaks every saved source credential.** Before you rotate
`SECRET_KEY`, set `SECRETS_ENCRYPTION_KEY` to its current value, so the source credentials keep
working. Then rotate the two separately.

## Steps (one secret at a time)

1. Announce the window to the agency owners. Rotating `SECRET_KEY` signs everyone out.
2. Take a backup first (see [backup restore](backup-restore.md)).
3. Generate the new value on the VM, not on a laptop, for example
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Don't echo it into a shared
   terminal log.
4. Put the new value in `.env` (`chmod 600` stays on). Keep the old one in a password manager
   until step 7.
5. Restart the services: `docker compose -f docker-compose.prod.yml up -d` (migrations run first).
6. Verify:
   - `https://<DOMAIN>/api/v1/health/ready` is OK.
   - One person signs in again.
   - A requirement source's **Test** still passes. If it fails with a decrypt error, the
     encryption key changed: see the table above.
   - A vendor email or SMS sends from a test account.
7. Revoke the old value at the provider (SendGrid, Twilio, Anthropic, Voyage, AWS) and delete the
   copy from the password manager once the new one has worked for a day.

## If you rotated `SECRETS_ENCRYPTION_KEY` by mistake

Put the old value back in `.env` and restart. Saved credentials work again. Don't re-enter them
under the new key until the rotation is planned.

## Record it

Log the rotation in the change record: which secret, when, by whom, and the verification result.
Never write the values in it. The change record is the "Build Status.docx" doc, under the current
phase, unless the team names another place in this runbook.
