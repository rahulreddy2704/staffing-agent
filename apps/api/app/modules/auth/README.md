# auth module

Agencies, users, roles and invites: signup, login, the signed-in user's profile, the team list
and inviting teammates.

## Endpoints (under `/api/v1`)

| Method | Path                        | Who             | What |
|--------|-----------------------------|-----------------|------|
| POST   | `/auth/signup`              | public          | Create an agency and its owner, start a session |
| POST   | `/auth/login`               | public          | Start a session |
| POST   | `/auth/logout`              | public          | Clear the session cookie |
| GET    | `/auth/me`                  | signed in       | Current user and agency |
| PATCH  | `/auth/me`                  | signed in       | Update your name |
| GET    | `/users`                    | signed in       | Team members |
| GET    | `/invites`                  | owner, admin    | All invites with status |
| POST   | `/invites`                  | owner, admin    | Invite (or re-invite) an admin or recruiter |
| POST   | `/invites/{id}/revoke`      | owner, admin    | Revoke an open invite |
| POST   | `/invites/preview`          | public (token)  | What an invite link is for |
| POST   | `/invites/accept`           | public (token)  | Create the account and start a session |
| POST   | `/auth/change-password`     | signed in       | Change your password (other sessions stay) |
| POST   | `/users/{id}/deactivate`    | owner, admin    | Sign a teammate out for good (not yourself, not the last owner) |
| POST   | `/users/{id}/reactivate`    | owner, admin    | Let them sign in again |
| POST   | `/users/{id}/password-reset`| owner, admin    | A 24-hour single-use reset link, shown to you |
| POST   | `/password-resets/preview`  | public (token)  | Who a reset link is for |
| POST   | `/password-resets/complete` | public (token)  | Set the new password |
| GET    | `/system/status`            | owner, admin    | What the server has set up, as booleans |

Sessions come back only as an httpOnly `sp_session` cookie; the body carries the user, agency
and expiry, never the token.

## Key decisions

- **One account per email** across the platform (unique index on `users.email`, stored
  lowercase), so login is just email and password.
- **Cross-tenant lookups** go through the `lookup_login` and `lookup_invite` SQL functions
  (`cross_tenant_lookup()`). They return ids only; everything after runs in a tenant session.
- **Invite links:**
  - The token is derived from `SECRET_KEY`, the invite id and a nonce. Only its hash is stored,
    and the Celery task gets ids plus the nonce and re-derives the token.
  - Re-inviting sets a new nonce, so the old link dies, and the task skips a superseded or
    closed invite.
  - `invite_url` is returned to the inviter only with the console email backend (development).
    Otherwise the link goes only to the invitee.
  - Limits: `INVITE_RESEND_COOLDOWN_SECONDS` between resends, and `INVITE_DAILY_LIMIT` per
    agency per day (429 when exceeded).
- **Owners are created only by signup.** Invites can grant admin, recruiter or bench_sales, and
  a CHECK constraint forbids `owner`.
- **Recruitment switch and the `bench_sales` role (BS7, `access.py`):** `PATCH /agency/settings`
  takes `recruitment_enabled` (owners and admins). While it is off, or for a `bench_sales` user,
  the recruiting routes answer 403: put `dependencies=[recruitment_only]` on a route that only
  serves recruiting, and `in_job_scope` / `in_match_scope` on a route shared with Bench Sales (a
  requirement is a job order of kind `external_requirement`, which is never gated). Public
  routes (webhooks, unsubscribe, `/screens/{token}`) stay open. Background tasks call
  `recruitment_enabled_for(agency_id)`. See docs/decisions/017-recruitment-switch.md.
- **Invite-only signup:** with `SIGNUP_CODE` set (required in production), signup needs the
  code. Login and signup are rate limited per client IP (`AUTH_RATE_LIMIT_PER_MINUTE`).
- **Only owners act on owners** (deactivate, reset links), so an admin can't take over or lock
  out an owner (`accounts.py`).
- **Owners are created only by signup.** Invites can grant admin or recruiter, and a CHECK
  constraint forbids `owner`.
- **Names** reject control and text-direction characters, because they reach email subjects
  and logs.
- **Failed logins** are logged: a `user.login_failed` activity for a known user, or an app-log
  line with a hash prefix for an unknown email.
- **Activities:**
  - `agency.created`
  - `user.created` (`via`: signup, invite or seed), `user.updated`, `user.logged_in`,
    `user.login_failed`
  - `invite.created`, `invite.resent`, `invite.sent` (system), `invite.revoked`,
    `invite.accepted`
  - `user.password_changed`, `user.deactivated`, `user.reactivated`,
    `user.password_reset_created`, `user.password_reset`

See docs/decisions/003-auth-sessions.md for what's deferred, especially email verification
before public signup.
