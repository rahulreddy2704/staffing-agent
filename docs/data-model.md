# Data model

The schema of record is `apps/api/migrations/`. Every table has:
- `id` (uuid), `created_at` and `updated_at`;
- `agency_id` (FK → agencies, `ON DELETE CASCADE`), except `agencies` itself;
- row-level security with a `tenant_isolation` policy that has no bypass;
- same-agency foreign keys for any reference to another tenant table:
  `(agency_id, x_id) → target(agency_id, id)`, default `NO ACTION`.

## C0: Foundation

### agencies
| Column   | Type         | Notes                                   |
|----------|--------------|-----------------------------------------|
| name     | varchar(200) |                                         |
| plan     | varchar(50)  | default `trial`                         |
| settings | jsonb        | per-agency configuration, default `{}`  |

RLS key: `id` (an agency sees only itself). The app role can't delete agencies.

### users
| Column        | Type         | Notes                                                     |
|---------------|--------------|-----------------------------------------------------------|
| agency_id     | uuid         | one agency per user                                       |
| email         | varchar(320) | unique across the platform, stored lowercase (CHECK)      |
| name          | varchar(200) | no control characters                                     |
| password_hash | varchar(255) | Argon2id                                                  |
| role          | varchar(20)  | `owner`, `admin` or `recruiter` (CHECK)                   |
| is_active     | boolean      | default true; inactive users can't sign in or use tokens  |
| last_login_at | timestamptz  |                                                           |

`UNIQUE (agency_id, id)` is the target of same-agency foreign keys. Users are deactivated, never
deleted: the app role has no DELETE on `users`.

### invites
| Column             | Type         | Notes                                                     |
|--------------------|--------------|-----------------------------------------------------------|
| agency_id          | uuid         |                                                           |
| email              | varchar(320) | lowercase                                                 |
| role               | varchar(20)  | `admin` or `recruiter` (CHECK: never `owner`)             |
| token_nonce        | varchar(32)  | random; the link token is HMAC(SECRET_KEY, id + nonce)    |
| token_hash         | varchar(64)  | SHA-256 of the link token; unique; the token isn't stored |
| invited_by_user_id | uuid         | same-agency FK → users                                    |
| expires_at         | timestamptz  | 7 days by default (`INVITE_TTL_DAYS`)                     |
| accepted_at        | timestamptz  |                                                           |
| accepted_user_id   | uuid         | same-agency FK → users                                    |
| revoked_at         | timestamptz  |                                                           |

Status is derived: accepted, revoked, expired or pending. A partial unique index
(`uq_invites_open_email`) allows one open invite per email per agency.

### activities
| Column        | Type         | Notes                                                   |
|---------------|--------------|---------------------------------------------------------|
| agency_id     | uuid         |                                                         |
| actor_type    | varchar(16)  | `user`, `system` or `ai` (CHECK)                        |
| actor_user_id | uuid         | same-agency FK → users; set when the actor is a user    |
| entity_type   | varchar(64)  | e.g. `invite`                                           |
| entity_id     | uuid         |                                                         |
| action        | varchar(100) | `<entity>.<verb>`, e.g. `invite.created`                |
| metadata      | jsonb        | JSON-safe details                                       |
| occurred_at   | timestamptz  | default now()                                           |

Indexes: `(agency_id, occurred_at)`, `(agency_id, entity_type, entity_id)` and
`(agency_id, action, occurred_at)`. The app role has `SELECT, INSERT` only (append-only).
`GET /activities` pages with an `(occurred_at, id)` cursor and hides `invite` activity from
recruiters.

Actions logged in C0:
- agency: `agency.created`
- users: `user.created`, `user.updated`, `user.logged_in`, `user.login_failed`
- invites: `invite.created`, `invite.resent`, `invite.sent`, `invite.revoked`, `invite.accepted`

### Lookup functions (SECURITY DEFINER)
These are the only cross-agency reads. The app role may execute them; nobody else can.

| Function | Returns |
|---|---|
| `lookup_login(p_email text)` | `user_id, agency_id, password_hash, is_active` |
| `lookup_invite(p_token_hash text)` | `invite_id, agency_id` |
