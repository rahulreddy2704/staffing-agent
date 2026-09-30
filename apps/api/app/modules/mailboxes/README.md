# mailboxes module (BS5)

Each recruiter's own outgoing mailbox, so vendor emails come from them and replies land in their
inbox. C4's outreach can send through it too.

| Method | Path | What |
|---|---|---|
| GET | `/me/mailbox` | `{mailbox}`, or `{mailbox: null}`. Never includes the password |
| PUT | `/me/mailbox` | `{from_name?, from_email, smtp_host, smtp_port, security, username, password?}`. Signs in first, then saves; a wrong password is a 400 and nothing is saved. `password` may be left out to keep the saved one when the host and username don't change |
| POST | `/me/mailbox/test` | Signs in again and records `verified_at` or `last_error` |
| DELETE | `/me/mailbox` | Disconnects |

- **Providers.** SMTP over SSL (465) or STARTTLS (587). Gmail and Google Workspace need an app
  password, which needs 2-Step Verification. Microsoft 365 is retiring password sign-in for
  SMTP, so it will need an OAuth provider (see ADR 010).
- **Credentials.** The password is encrypted with `SECRETS_ENCRYPTION_KEY`
  (`core/secrets.py`) and decrypted only in `smtp_config()`, right before a connection.
- **Network.** Connections live in `integrations/smtp_sender.py`. In production it refuses
  servers on private addresses (BS1's `check_public_host`).
