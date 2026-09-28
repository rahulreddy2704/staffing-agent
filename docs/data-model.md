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

## C1: Candidates

Extensions: `vector` (pgvector). Helper functions: `sp_array_text(text[])` and
`sp_lower_array(text[])`, both `IMMUTABLE`, which the generated columns below use.

### candidates
| Column             | Type          | Notes |
|--------------------|---------------|-------|
| full_name          | varchar(200)  | |
| name_key           | varchar(200)  | normalized, surname first ("smith john"), for duplicate detection; indexed with `varchar_pattern_ops` |
| emails / phones    | text[]        | lowercase emails, E.164 phones; the first is primary; GIN indexes |
| linkedin_url       | varchar(300)  | normalized `linkedin.com/in/<slug>` |
| title              | varchar(200)  | current or most recent title |
| summary            | text          | the resume's own summary, never generated |
| city, state, country | varchar(100) | US states as two-letter codes, US as `US` |
| work_authorization | varchar(20)   | `us_citizen`, `green_card`, `gc_ead`, `h1b`, `h4_ead`, `l2_ead`, `opt_ead`, `cpt`, `tn`, `other` (CHECK); null = not stated |
| skills             | text[]        | as written |
| skill_keys         | text[]        | generated: lowercased skills; GIN |
| years_experience   | numeric(4,1)  | calculated from dated roles |
| rate_expectation, rate_unit | numeric(10,2), `hour`/`year` | set together (CHECK) |
| availability       | varchar(200)  | |
| source             | varchar(20)   | `resume_upload` or `csv_import` |
| source_detail      | varchar(200)  | the ATS's source, e.g. "Dice" |
| status             | varchar(20)   | `active` (default), `placed`, `inactive`, `do_not_use` |
| sms_opt_in         | boolean       | default false: no SMS consent assumed |
| email_opt_out      | boolean       | default false |
| last_contacted_at  | timestamptz   | |
| edited_fields      | text[]        | fields a recruiter edited; parses and imports leave them alone |
| search_vector      | tsvector      | generated from name, title, skills, location and summary; GIN |

`UNIQUE (agency_id, id)` is the target of same-agency foreign keys.

### candidate_imports
| Column | Type | Notes |
|---|---|---|
| kind | varchar(10) | `resumes` or `csv` |
| status | varchar(20) | `pending_mapping`, `queued`, `processing`, `completed`, `failed`. For resume batches, the API derives it from the resumes |
| filename, file_key | varchar | CSV only |
| preview | jsonb | CSV: headers, sample rows, suggested mapping, delimiter, encoding |
| column_mapping | jsonb | CSV: `{header: field}` |
| total_rows, created_count, merged_count, skipped_count, failed_count | integer | CSV counters. Resume batches are counted from their resumes |
| row_errors | jsonb | `[{row, message}]`, the first 200 |
| error_message | varchar(500) | |
| created_by_user_id | uuid | same-agency FK → users |
| started_at, completed_at | timestamptz | |

### candidate_resumes
| Column | Type | Notes |
|---|---|---|
| candidate_id | uuid | same-agency FK → candidates. Null until parsed (or failed), unless uploaded to a candidate |
| import_id | uuid | same-agency FK → candidate_imports |
| version | integer | `UNIQUE (candidate_id, version)`. Set when parsed |
| filename, content_type, file_size | | the type is checked from the bytes |
| file_key | varchar(300) | `agencies/<agency>/resumes/<id>` |
| file_sha256 | varchar(64) | identical files are recorded as `duplicate` |
| status | varchar(20) | `queued`, `parsed`, `failed`, `duplicate` |
| match_reason | varchar(30) | `email`, `phone`, `linkedin`, `name`, `uploaded_to_candidate`. Null = created a new candidate |
| error_message, attempts | | shown to the user; retry increments `attempts` |
| raw_text | text | extracted text, at most 60,000 characters |
| parsed_json | jsonb | the grounded parse, plus `_dropped` (the fields grounding removed) |
| prompt_id, model, parsed_at | | the AI audit trail, e.g. `resume_parse@v1` |
| uploaded_by_user_id | uuid | same-agency FK → users |
| search_vector | tsvector | generated from `raw_text`; GIN |

### candidate_embeddings
| Column | Type | Notes |
|---|---|---|
| candidate_id | uuid | unique; same-agency FK → candidates |
| model | varchar(100) | e.g. `voyage-4` |
| content_sha256 | varchar(64) | hash of the model and embedded text; unchanged text isn't re-embedded |
| embedding | vector(1024) | no ANN index yet (C3) |

Actions logged in C1:
- candidates: `candidate.created`, `candidate.merged`, `candidate.updated`, `candidate.embedded`
- resumes: `resume.uploaded`, `resume.parsed`, `resume.parse_failed`, `resume.duplicate`,
  `resume.retry_requested`
- imports: `import.created`, `import.started`, `import.completed`, `import.failed`
