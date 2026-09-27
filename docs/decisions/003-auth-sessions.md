# 003: Sessions, invites and what C0 leaves for later

**Status:** accepted (C0, 2026-09-27). Revised the same day after a security review.

## Decision

- **Tokens.** A signed JWT (HS256, 12 hours by default) carries the user and agency ids. Every
  request reloads the user inside the token's agency. Deactivation and role changes therefore
  apply immediately, and a token naming the wrong agency finds no user.
- **Browser sessions.**
  - The API returns the JWT only as an httpOnly, SameSite=Lax cookie (`sp_session`), never in a
    response body, so page scripts can't read or exfiltrate it.
  - The web app reaches the API through Next.js rewrites on the same origin.
  - API clients read the cookie and may send it back as `Authorization: Bearer`.
- **Accounts.** One account per email across the platform, so login needs only email and
  password. Signup creates the agency and its owner; everyone else joins by invite.
- **Invites.**
  - The link token is `HMAC(SECRET_KEY, invite id + nonce)`. Only its SHA-256 is stored, and
    the worker re-derives it, so it never sits in the database, the task queue or task logs.
  - A new nonce rotates the link. Links are single use and expire after 7 days.
  - Owners and admins can invite admins or recruiters. Nobody can be invited as owner.
  - The link goes only to the invitee's email. It's shown to the inviter only when email isn't
    really sent (`EMAIL_BACKEND=console`, which production refuses). Otherwise an admin could
    accept an invite for an outside address and hold that email's only account.
  - Abuse limits: 60 seconds between resends to one address, and 50 invites per agency per day
    (both configurable).
  - SendGrid click tracking is off, so links aren't rewritten through a redirector.
- **Login.** The error is generic, and the password is always checked (against a dummy hash for
  unknown emails), so timing doesn't reveal which accounts exist. Failed attempts are logged:
  - known user: a `user.login_failed` activity in that agency;
  - unknown email: an app-log line with a hash prefix of the address.
- **Configuration fails closed.** `ENVIRONMENT` is required, and the production image sets it.
  Production refuses:
  - the dev `SECRET_KEY`;
  - `COOKIE_SECURE=false`;
  - console email;
  - a non-https `WEB_APP_URL`;
  - a `DATABASE_URL` equal to the owner URL.

## CSRF

The cookie is explicitly SameSite=Lax, so browsers don't attach it to cross-site POSTs. That
covers every mutating endpoint, including body-less ones like revoke and logout. Endpoints that
take a body also accept only JSON (FastAPI won't parse a form or `text/plain` body as JSON).
SameSite doesn't separate sibling subdomains, so an Origin check (or CSRF token) and a
`__Host-` cookie name are deferred to C13, before the app runs on a shared parent domain.

## Deferred

| Item | Why it can wait | Where |
|---|---|---|
| **Email verification at signup** | Anyone can register an address they don't own, which locks out its real owner. Signup's 409 also reveals whether an email is registered. The fix is a verification step, with a generic signup response. **Do it before signup is open to the public.** | C12 (onboarding) |
| Rate limiting on login, signup and accept | Only the invite limits exist today | C13 |
| Refresh tokens and "sign out everywhere" | 12-hour sessions; deactivation already takes effect immediately | C13 |
| IP address and user agent on login activities | Needs trusted proxy headers | C13 |
| Changing roles, deactivating users, ownership transfer | Team settings. Users are deactivated, never deleted: the app role can't delete them | C12 |
| One person in several agencies | Not needed for pilots; emails are unique | Later |
| `make dev` verified in Docker | Docker Desktop wasn't installed on the build machine. Everything else was verified natively | Next session |
