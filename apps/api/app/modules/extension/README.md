# extension module (BS5)

The API side of the Chrome extension (`apps/extension`): the tokens it signs in with, and the
prepared submissions it fills application forms from. The extension never submits a form
(rule 15).

## Endpoints (under `/api/v1`)

The portal side needs a signed-in session:

| Method | Path | What |
|---|---|---|
| GET | `/me/extension-tokens` | The user's live tokens (label, prefix, created, last used, expires) |
| POST | `/me/extension-tokens` | `{label}`. Returns the token (`spx_…`) **once**, plus its details. At most 10 live tokens |
| DELETE | `/me/extension-tokens/{id}` | Revoke |

The extension side needs `Authorization: Bearer spx_…`:

| Method | Path | What |
|---|---|---|
| GET | `/extension/me` | `{user, agency}` |
| GET | `/extension/submissions?url=` | The user's own ready submissions, with what a form needs (see below). `matches_page` marks the ones for the page's posting, and they come first |
| GET | `/extension/submissions/{id}/resume` | The file to attach |
| POST | `/extension/submissions/{id}/applied` | The recruiter submitted on the site. Checks rule 18 and is idempotent |

A prepared submission carries:
- the consultant's own details: name split into first and last, email, phone, city and state,
  LinkedIn, title, years;
- the visa as a label, and `requires_sponsorship` (null when the visa doesn't settle it);
- availability, the rate, and the resume's file name and type.

## How a token works

- `auth.get_extension_tenant` hashes the bearer token and calls `lookup_extension_token()`, a
  SECURITY DEFINER function. The function returns the agency, user and token ids of a live
  token only (not revoked, not expired). The request then runs in that agency's tenant
  session.
- Session JWTs aren't accepted here, and extension tokens aren't accepted anywhere else.
- `last_used_at` is bookkeeping: it's written at most every 10 minutes and isn't logged as an
  activity.

## Matching a page to its posting

`service.posting_key()` reduces a link to "site | posting id". The id is a UUID (Dice), a long
number (Greenhouse, LinkedIn) or Indeed's `jk`, or Greenhouse's `gh_jid` on a company's own
careers page. That way the job page, its apply wizard and tracking parameters all compare equal.
