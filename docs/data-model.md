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
| role          | varchar(20)  | `owner`, `admin`, `recruiter` or `bench_sales` (CHECK)    |
| is_active     | boolean      | default true; inactive users can't sign in or use tokens  |
| last_login_at | timestamptz  |                                                           |
| session_version | integer    | default 0; bumped by logout, password change and reset. A token's `sv` must match (0032) |
| mfa_secret    | bytea        | null; encrypted TOTP secret, set at setup (0033)          |
| mfa_enabled_at | timestamptz | null; set once a code proves the app has the secret (0033) |
| mfa_last_step | bigint       | null; last TOTP time step used, so a code works once (0033) |

`UNIQUE (agency_id, id)` is the target of same-agency foreign keys. Users are deactivated, never
deleted: the app role has no DELETE on `users`.

### invites
| Column             | Type         | Notes                                                     |
|--------------------|--------------|-----------------------------------------------------------|
| agency_id          | uuid         |                                                           |
| email              | varchar(320) | lowercase                                                 |
| role               | varchar(20)  | `admin`, `recruiter` or `bench_sales` (never `owner`)     |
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
| `lookup_due_sources(p_now timestamptz, p_limit integer)` | `agency_id, source_id` of every due source (BS1 scheduler) |
| `lookup_extension_token(p_token_hash text)` | `agency_id, user_id, token_id` of a live Chrome extension token (BS5) |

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

## C2: Job orders

### agencies (new column)
| Column | Type | Notes |
|---|---|---|
| inbound_email_token | varchar(32) | random hex, unique; the address is `jobs+<token>@INBOUND_EMAIL_DOMAIN`. Existing agencies were backfilled, and it can be rotated |

New lookup function: `lookup_inbound_address(p_token text) -> agency_id`.

### clients
| Column | Type | Notes |
|---|---|---|
| name | varchar(200) | |
| name_key | varchar(200) | normalized (no case, punctuation or legal suffix); `UNIQUE (agency_id, name_key)` |
| website | varchar(300) | |
| contacts | jsonb | `[{name, email, phone, title}]` |
| notes | text | |

`UNIQUE (agency_id, id)` is the target of same-agency foreign keys.

### job_orders
| Column | Type | Notes |
|---|---|---|
| client_id | uuid | same-agency FK -> clients; null for confidential or unassigned |
| owner_user_id | uuid | same-agency FK -> users; null = unassigned (emailed jobs) |
| title | varchar(200) | null while a parse runs; required to activate |
| status | varchar(20) | `draft` (default), `active`, `on_hold`, `filled`, `closed` |
| priority | varchar(10) | `low`, `normal` (default), `high`, `urgent` |
| source | varchar(10) | `manual`, `paste`, `email` |
| received_at | timestamptz | when the job order arrived; starts the time-to-submit clock |
| activated_at, closed_at | timestamptz | |
| description_raw | text | pasted or emailed text, plus attachment text |
| parse_status | varchar(10) | `queued`, `parsed`, `failed`; null for typed-in jobs |
| parse_error | varchar(500) | shown to the user |
| parsed_json | jsonb | the grounded parse, plus `_dropped` |
| prompt_id, model, parsed_at | | AI audit trail (`job_parse@v1`) |
| must_have_skills / nice_to_have_skills | text[] | as written; a skill is in one list only |
| min_years_experience | numeric(4,1) | |
| city, state, country | varchar(100) | US states as two-letter codes |
| remote_type | varchar(10) | `onsite`, `hybrid`, `remote` |
| employment_type | varchar(20) | `contract`, `contract_to_hire`, `direct_hire` |
| duration_text | varchar(100) | "6 months, likely extension" |
| start_date | date | |
| openings | integer | 1 or more, default 1 |
| bill_rate | numeric(10,2) | what the client pays the agency |
| pay_rate_min, pay_rate_max | numeric(10,2) | what the candidate earns; min <= max (CHECK) |
| rate_unit | varchar(10) | `hour` or `year`; required when any rate is set (CHECK) |
| work_auth_allowed | text[] | C1's work authorization values (CHECK); empty = not restricted |
| c2c_allowed | boolean | null = not stated |
| interview_process | text | |
| edited_fields | text[] | fields a recruiter set; a re-parse never overwrites them |
| search_vector | tsvector | generated from title, skills, location and description; GIN |

Indexes: `(agency_id, status, received_at)`, `(agency_id, owner_user_id)` and
`(agency_id, client_id)`.

### job_intake_emails
| Column | Type | Notes |
|---|---|---|
| job_id | uuid | same-agency FK -> job_orders; unique |
| message_id | varchar(300) | `UNIQUE (agency_id, message_id)`, so a redelivered email makes no second job |
| from_email, from_name, subject | | |
| spf, dkim | varchar | as reported by SendGrid |
| attachment_names | text[] | |
| file_key | varchar(300) | the raw fields in file storage |
| received_at | timestamptz | the email's Date header, capped at the arrival time |

Actions logged in C2:
- jobs: `job.created`, `job.parsed`, `job.parse_failed`, `job.reparse_requested`, `job.updated`,
  `job.activated`, `job.status_changed`
- clients: `client.created`, `client.updated`
- the forwarding address: `intake_address.rotated`

## C3: Matching

### job_embeddings
| Column | Type | Notes |
|---|---|---|
| job_id | uuid | same-agency FK -> job_orders; unique |
| model | varchar(100) | |
| content_sha256 | varchar(64) | the embedded text and model; an unchanged job isn't embedded again |
| embedding | vector(1024) | |

### match_runs
| Column | Type | Notes |
|---|---|---|
| job_id | uuid | same-agency FK -> job_orders |
| status | varchar(20) | `queued`, `completed`, `failed` |
| trigger | varchar(20) | `activation`, `reactivation` (on hold -> active), `manual` |
| requested_by_user_id | uuid | same-agency FK -> users; null when the system started it |
| inputs_sha256 | varchar(64) | the job fields the run read; a later edit makes the results out of date |
| ranker | varchar(10) | `ai` or `rules` (the AI was off or failed) |
| used_embeddings | boolean | |
| prompt_id, model | | AI audit trail (`match_rerank@v1`) |
| candidates_total, eligible_count, retrieved_count, ranked_count | integer | the funnel |
| excluded | jsonb | how many each hard filter removed: `status`, `opted_out`, `work_authorization`, `location`, `rate` |
| timings | jsonb | milliseconds per stage: `embed`, `filter`, `retrieve`, `rank`, `total` |
| warning, error | varchar | shown to the user |
| completed_at | timestamptz | |

Index: `(agency_id, job_id, created_at)`.

### matches
| Column | Type | Notes |
|---|---|---|
| job_id, candidate_id | uuid | same-agency FKs; `UNIQUE (job_id, candidate_id)` |
| run_id | uuid | same-agency FK -> match_runs: the latest run that ranked it |
| score | integer | 0-100 (CHECK); the AI's when `scored_by` is `ai` |
| rank | integer | 1 = best in the latest run; null when the latest run didn't rank it |
| scored_by | varchar(10) | `ai` or `rules` |
| rules_score | integer | kept next to an AI score |
| similarity | float | vector cosine similarity; null without embeddings |
| reasons | jsonb | `{summary, strengths, gaps}` (plus `dropped`: AI strengths grounding removed) |
| skill_coverage | jsonb | `[{skill, kind: must/nice, found, evidence: skills/resume}]` |
| flags | text[] | `work_authorization_unknown`, `location_unknown`, `rate_above_max` |
| status | varchar(20) | `new`, `shortlisted`, `rejected`, `contacted` |
| rejection_reason | varchar(30) | required exactly when rejected (CHECK): `missing_skills`, `not_enough_experience`, `rate_too_high`, `location`, `work_authorization`, `not_available`, `not_interested`, `other` |
| rejection_note | varchar(500) | required for `other` |
| decided_by_user_id, decided_at | | who made the latest decision |
| contacted_at, contact_channel | | `phone`, `email`, `sms`, `other` |

Indexes: `(agency_id, job_id, status)` and `(agency_id, candidate_id)`.

Actions logged in C3:
- runs: `match_run.requested`, `match_run.completed`, `match_run.failed`
- matches: `match.shortlisted`, `match.rejected`, `match.reset`, `match.contacted` (no
  candidate names in the metadata)

## BS0: Consultant bench fields

### candidates (new columns)
| Column | Type | Notes |
|---|---|---|
| is_bench | boolean | default false |
| bench_status | varchar(20) | `on_bench`, `marketing`, `submitted`, `interviewing`, `placed`, `paused`; set exactly when `is_bench` (CHECK) |
| bench_since | date | set exactly when `is_bench` (CHECK); days on bench is computed from it |
| visa_expiry | date | |
| target_rate_min, target_rate_max | numeric(10,2) | not negative, min ≤ max (CHECKs) |
| target_rate_unit | varchar(10) | `hour`/`year`; required with either rate (CHECK) |
| tax_terms_ok | text[] | `c2c`, `w2`, `1099` (CHECK); default `{}` |
| relocation_ok | boolean | null = not known |
| preferred_locations | text[] | as written, at most 10; default `{}` |
| remote_only | boolean | default false |
| marketing_owner_user_id | uuid | same-agency FK → users |

`work_authorization` is also the visa; BS0 adds `stem_opt_ead` to its CHECK here and on
`job_orders.work_auth_allowed`.

Indexes: `(agency_id, is_bench, bench_status)` and `(agency_id, marketing_owner_user_id)`.

`agencies.settings.bench_sales_enabled` (default true) shows or hides the Bench Sales section.
`agencies.settings.recruitment_enabled` (missing means true; signup writes
`NEW_AGENCY_RECRUITMENT_ENABLED`, default false) closes jobs, outreach, inbox, pre-screen and
submittals (ADR 017).

Actions logged in BS0:
- candidates: `candidate.bench_added` (`status`), `candidate.bench_removed` (`from`),
  `candidate.bench_status_changed` (`from`, `to`); other bench fields use `candidate.updated`
- agencies: `agency.settings_updated` (the changed settings, e.g. `bench_sales_enabled`)

## BS1: Requirement sources

### sources
| Column | Type | Notes |
|---|---|---|
| name | varchar(100) | unique per agency |
| adapter | varchar(20) | `email_inbox`, `dice`, `indeed`, `linkedin` |
| provider | varchar(20) | `imap`, `apify` (Dice), `theirstack` (Indeed, LinkedIn); the pair must be in the adapter registry |
| config | jsonb | the adapter's settings, validated by its Pydantic model; never credentials |
| secret_encrypted | bytea | password or API key, Fernet-encrypted under `SECRETS_ENCRYPTION_KEY`; never returned |
| schedule_minutes | integer | 15-1440 (CHECK), default 120 |
| enabled | boolean | default true; can't be on without a secret |
| cursor | jsonb | adapter state between runs, e.g. `{uidvalidity, last_uid}`; reset when the mailbox changes |
| next_run_at, last_run_at, last_success_at | timestamptz | |
| last_status | varchar(20) | `succeeded`, `failed` |
| last_error | varchar(1000) | shown on the settings page |
| consecutive_failures | integer | each one doubles the wait before the next run, up to a day |
| created_by_user_id | uuid | same-agency FK -> users |

Index: `next_run_at WHERE enabled` (the scheduler's scan).

### source_runs
| Column | Type | Notes |
|---|---|---|
| source_id | uuid | same-agency FK -> sources |
| trigger | varchar(20) | `schedule`, `manual` |
| status | varchar(20) | `succeeded`, `failed`; a row is written once, when the run ends |
| requested_by_user_id | uuid | same-agency FK -> users; null for scheduled runs |
| started_at, finished_at, since | timestamptz | `since` is what the adapter was asked for |
| fetched_count, created_count, duplicate_count, skipped_count | integer | skipped: auto-replies, bounces, empty messages |
| error | varchar(1000) | |
| details | jsonb | adapter notes: emails read and split, searches and their result counts |

Index: `(agency_id, source_id, started_at)`.

### raw_postings
One row per requirement as a source delivered it; a vendor email listing three requirements
is three rows. BS2 turns them into `job_orders`.

| Column | Type | Notes |
|---|---|---|
| source_id, run_id | uuid | same-agency FKs -> sources, source_runs |
| external_id | varchar(500) | the board's job id, or `<Message-ID>#<n>`; `UNIQUE (agency_id, source_id, external_id)` |
| source_message_id | varchar(300) | the email's Message-ID (null for boards) |
| url | varchar(2000) | http(s) only |
| title, company, location_text | varchar | |
| body | text | the requirement text; for emails, the vendor's intro and signature are included |
| posted_at, fetched_at | timestamptz | |
| last_seen_at | timestamptz | updated when a later run returns the same item (boards) |
| sender_email, sender_name | varchar | the vendor who emailed it |
| raw | jsonb | provider fields for BS2: subject, split rule, employment type, pay text, skills |
| text_cleared_at | timestamptz | set when the BS8 gate cleared the text; null otherwise |
| file_key | varchar(300) | the original `.eml` in file storage |
| content_hash | varchar(64) | sha256 of title, sender or company, and body; `UNIQUE (agency_id, content_hash)` skips exact repeats |
| ingest_failed_at | timestamptz | null; set when turning it into a requirement failed (logged as `requirement.ingest_failed`). Ingest skips these, so they can't hold back the batch |

Indexes: `(agency_id, fetched_at)`, `(agency_id, source_id, fetched_at)`,
`(agency_id, source_message_id)`.

Lookup function: `lookup_due_sources(p_now timestamptz, p_limit integer)` returns
`agency_id, source_id` for enabled sources whose `next_run_at` has passed.

Actions logged in BS1:
- sources: `source.created`, `source.updated` (`fields`, never values), `source.deleted`
- runs: one `source.ran` (`fetched`, `created`, `duplicates`) or `source.failed` (`error`)
  per run, never one per posting

## BS2: C2C requirement finder

### job_orders (new columns)
A vendor requirement is a job order with `kind = external_requirement`. C2's columns keep
their meaning: on a requirement, `work_auth_allowed` (visas accepted) and `c2c_allowed` are
set by the classifier, and a recruiter's edit still wins.

| Column | Type | Notes |
|---|---|---|
| kind | varchar(30) | `client_job_order` (default), `external_requirement` |
| work_auth_blocked | text[] | work authorizations the posting refuses ("No H1B"); same values as `work_auth_allowed` (CHECK) |
| tax_terms | text[] | `c2c`, `w2`, `1099` the posting accepts (CHECK); empty = not stated |
| c2c_confidence | numeric(3,2) | 0-1 (CHECK); the classifier's certainty in `c2c_allowed`, 1.00 after a recruiter's edit |
| third_party_ok | boolean | false = "no third party / no layers"; null = not stated |
| classification | jsonb | `{version, evidence: [{field, text}]}`: the clause each verdict came from |
| external_id | varchar(500) | the source's id for the posting |
| posting_url | varchar(2000) | where to apply |
| posted_at | timestamptz | when the vendor posted it (never in the future) |
| expires_at | timestamptz | `coalesce(posted_at, received_at)` + `REQUIREMENT_FRESH_DAYS`; past it the requirement leaves the feed |
| vendor_id | uuid | same-agency FK -> vendors |
| vendor_contact_email, vendor_contact_name | varchar(320), varchar(200) | who to send resumes to |
| end_client | varchar(200) | the named end client (placeholders ignored) |
| apply_method | varchar(20) | `email`, `portal`, `easy_apply`, `unknown`; set exactly on requirements (CHECK) |
| dedupe_group_id | uuid | shared by the same role from several vendors; a lone posting's is its own id |
| source_id | uuid | same-agency FK -> sources; the requirement source it was fetched from |
| raw_posting_id | uuid | same-agency FK -> raw_postings; `UNIQUE (agency_id, raw_posting_id)` |

Indexes: `(agency_id, kind, received_at)`, `(agency_id, dedupe_group_id)`,
`(agency_id, vendor_id)`, `(agency_id, source_id)`.

`job_orders.source` gains `inbox` (a vendor inbox source) and `board` (a job-board source).

### vendors
| Column | Type | Notes |
|---|---|---|
| company | varchar(200) | as the posting names it; a recruiter can rename |
| company_key | varchar(200) | normalized name; `UNIQUE (agency_id, company_key)` |
| domain | varchar(253) | the vendor's email domain, never a free-mail one; unique per agency when set |
| contacts | jsonb | `[{name, email}]`, at most 20 |
| tier | smallint | 1-3 (CHECK), set by a recruiter |
| response_rate | numeric(4,3) | 0-1 (CHECK); replied / sent, refreshed by BS6 |
| notes | text | |

`UNIQUE (agency_id, id)` is the target of `job_orders.vendor_id`.

Actions logged in BS2:
- requirements: `requirement.created` (`via`, `c2c`, `vendor`, `duplicate`),
  `requirement.updated` (`fields`), `requirement.grouped` (`group_id`),
  `requirement.ungrouped` (`group_id`, `others_group_id`)
- vendors: `vendor.created` (`company`, `domain`), `vendor.updated` (`fields`)

## BS3: Bench matching and hotlists

### matches (new status)
`status` gains `applied` (migration 0012): BS5 sets it when the consultant's submission for that
requirement goes out, and a match run marks it for anyone already sent there. It can't be
changed from the Matches tab (409); the submission is followed up in Submissions instead.

### hotlist_runs
One ranking of the open job orders for one bench consultant. Runs requested together (the
morning run, a refresh, new jobs) share a `batch_id` and are ranked by one task.

| Column | Type | Notes |
|---|---|---|
| candidate_id | uuid | same-agency FK -> candidates |
| batch_id | uuid | the runs ranked together |
| status | varchar(20) | `queued`, `completed`, `failed` |
| trigger | varchar(20) | `schedule` (11:00 UTC), `new_job`, `manual` |
| requested_by_user_id | uuid | null when the system started it |
| started_at | timestamptz | |
| inputs_sha256 | varchar(64) | the consultant's profile and bench terms; a later edit makes the list stale |
| ranker, prompt_id, model | varchar | `ai` or `rules` |
| used_embeddings | bool | |
| jobs_total, eligible_count, ranked_count | int | open jobs, those passing the filters, those listed |
| excluded | jsonb | per filter: `decided`, `submitted`, `visa`, `tax_terms`, `rate`, `location`, `open` |
| timings | jsonb | ms per stage |
| warning, error | varchar | |
| completed_at | timestamptz | |

Indexes: `(agency_id, candidate_id, created_at)`, `(agency_id, batch_id)` and a partial index on
queued runs. `lookup_bench_agencies()` (SECURITY DEFINER) lists the agencies with a consultant
being marketed, for the morning run.

### hotlist_items
A job on a consultant's hotlist and the recruiter's decision about it. A refresh updates the
score and rank, never the decision.

| Column | Type | Notes |
|---|---|---|
| candidate_id, job_id | uuid | same-agency FKs; `UNIQUE (candidate_id, job_id)` |
| run_id | uuid | the latest run that listed it |
| score, rules_score | int | 0-100 |
| rank | int | 1 = best; null once a decided item drops off the list |
| scored_by | varchar(10) | `ai` or `rules` |
| similarity | float | cosine similarity, when both have vectors |
| reasons, skill_coverage | jsonb | as on `matches` |
| flags | text[] | what to confirm (unknown visa, tax terms, location; relocation) |
| assessed_sha256 | varchar(64) | what the AI read; unchanged pairs aren't sent again |
| first_ranked_at | timestamptz | |
| status | varchar(20) | `new`, `shortlisted`, `rejected` (needs a reason, CHECK) |
| rejection_reason, rejection_note | varchar | as on `matches` |
| decided_by_user_id, decided_at | uuid, timestamptz | |

Undecided items that drop off a list are deleted; a rejected job never comes back.

## BS4: Prepare and verify

### tailored_resumes
A consultant's resume tailored for one requirement. It only rewords, reorders and emphasizes;
every change traces to `base_resume_id`.

| Column | Type | Notes |
|---|---|---|
| candidate_id, job_id | uuid | same-agency FKs |
| base_resume_id | uuid | same-agency FK -> candidate_resumes: the version it traces to |
| status | varchar(20) | `generating`, `draft`, `approved`, `failed` (`approved` needs `approved_at`) |
| mode | varchar(10) | `ai` (reworded, each line traced) or `rules` (reordered only) |
| content | jsonb | header, summary, skills, experience, projects, education, certifications, hidden |
| diff | jsonb | the side-by-side changes against the base |
| blocked | jsonb | lines refused because they didn't trace, with the reason |
| warning, error, prompt_id, model | varchar | |
| created_by_user_id, edited_at | uuid, timestamptz | |
| approved_by_user_id, approved_at | uuid, timestamptz | an approved resume can't change |

### verifications
One run of the checklist for a consultant and requirement.

| Column | Type | Notes |
|---|---|---|
| candidate_id, job_id | uuid | same-agency FKs |
| checks | jsonb | `[{name, label, status: passed/failed/unknown, detail}]`, in panel order |
| passed_all | bool | |
| created_by_user_id | uuid | |
| overridden_by_user_id, override_reason, overridden_at | uuid, varchar(500), timestamptz | |
| overridden_checks | text[] | the failures accepted (`"rate: <detail>"`); a re-check keeps only identical ones |

### rtr_confirmations
The consultant's consent and right to represent for one requirement:
`UNIQUE (candidate_id, job_id)`; `method` is `email`, `phone`, `text`, `signed_document` or
`other`; with `note`, `confirmed_by_user_id` and `confirmed_at`.

## BS5: Apply button

### submissions
A bench consultant put forward for one requirement. It's created "ready" when the recruiter
clicks Apply, and goes to "applied" when the profile actually went out. BS6 tracks it from there.

| Column | Type | Notes |
|---|---|---|
| candidate_id | uuid | same-agency FK -> candidates |
| job_id | uuid | same-agency FK -> job_orders (the requirement) |
| vendor_id | uuid | same-agency FK -> vendors; copied from the requirement |
| tailored_resume_id | uuid | BS4's approved tailored resume (no FK yet: BS5's tests fake it) |
| end_client | varchar(200) | as the recruiter confirmed it (defaults to the requirement's) |
| end_client_key | varchar(200) | normalized, for rule 18; null for placeholders ("Confidential") |
| method | varchar(20) | `email`, `portal`, `easy_apply`, `unknown` |
| posting_url | varchar(2000) | http(s) only |
| vendor_contact_email | varchar(320) | where the vendor email went |
| rate_submitted, rate_unit | numeric(10,2), varchar(10) | both or neither (CHECK) |
| rtr_confirmed_at, rtr_confirmed_by_user_id | timestamptz, uuid | the consultant agreed to be represented |
| status | varchar(20) | `ready`, `applied`, `vendor_ack`, `interview`, `rejected`, `placed`, `withdrawn` |
| status_changed_at | timestamptz | every change; BS6 reads it |
| vendor_responded_at, interviewed_at, placed_at | timestamptz | BS6 (migration 0013): when it first reached each stage; a correction back along the path clears the later ones |
| followed_up_at | timestamptz | BS6: the recruiter's latest nudge to the vendor |
| applied_at, applied_by_user_id, applied_via | timestamptz, uuid, varchar(20) | set once, when it first went out; `applied_via` is `portal`, `email` or `extension` |
| note | text | |
| created_by_user_id | uuid | who prepared it (the extension offers a user their own) |

Constraints and indexes:
- A sent status needs `applied_at`, and `applied_at`, `applied_by_user_id` and `applied_via`
  are set together (CHECKs).
- One live submission per consultant and requirement:
  `UNIQUE (agency_id, candidate_id, job_id) WHERE status <> 'withdrawn'`.
- Indexes: `(agency_id, job_id)`, `(agency_id, vendor_id)`,
  `(agency_id, candidate_id, end_client_key)`, `(agency_id, status, status_changed_at)` and
  `(agency_id, applied_at)`.

Rule 18 isn't a unique index, because BS4's check can look back a limited number of days. It's
checked by `submissions.duplicates.find_duplicate()` under a row lock on the candidate, on every
path that sends.

### submission_emails
One vendor email, sent from the recruiter's own mailbox.

| Column | Type | Notes |
|---|---|---|
| submission_id | uuid | same-agency FK -> submissions |
| sender_user_id | uuid | same-agency FK -> users |
| to_email, cc_email | varchar(320) | |
| subject, body | varchar(300), text | as the recruiter sent them |
| resume_kind, attachment_name | varchar(10), varchar(255) | `tailored` or `base`; set when sent |
| status | varchar(10) | `queued`, `sent`, `failed`; `sent_at` is set exactly when sent (CHECK) |
| message_id | varchar(300) | generated before sending and reused on retries; unique |
| attempts, error | integer, varchar(1000) | |

### user_mailboxes
A recruiter's outgoing mailbox, used over SMTP. One per user: `UNIQUE (agency_id, user_id)`.

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | same-agency FK -> users |
| from_name, from_email | varchar(200), varchar(320) | |
| smtp_host, smtp_port, security | varchar(253), integer, varchar(10) | `ssl` or `starttls`; port 1-65535 (CHECK) |
| username | varchar(320) | |
| secret_encrypted | bytea | the password, encrypted with `SECRETS_ENCRYPTION_KEY`; never returned |
| verified_at, last_error, last_used_at | timestamptz, varchar(1000), timestamptz | |

### extension_tokens
The tokens the Chrome extension signs in with.

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | same-agency FK -> users |
| label | varchar(100) | |
| token_hash | varchar(64) | SHA-256 of the token; unique. The token itself is shown once |
| token_prefix | varchar(12) | the token's first characters, to tell tokens apart |
| expires_at | timestamptz | 90 days after creation |
| last_used_at | timestamptz | written at most every 10 minutes, and not logged (bookkeeping) |
| revoked_at | timestamptz | |

Actions logged in BS5:
- submissions: `submission.created` (`method`), `submission.updated` (`fields`),
  `submission.applied` (`from`, `to`, `via`, `method`, plus `source`, `verification` and
  `duplicate_check`, the facts the trust trail shows; absent on sends from before they were
  recorded), `submission.status_changed` (`from`,
  `to`, `note`), `submission.email_queued`, `submission.email_sent` and
  `submission.email_failed` (`to`, `error`). Each also carries `job_id`, `candidate_id` and
  `end_client`.
- mailboxes: `user_mailbox.connected`, `user_mailbox.updated`, `user_mailbox.tested`,
  `user_mailbox.test_failed`, `user_mailbox.disconnected` (`host`, `from_email`)
- extension: `extension_token.created`, `extension_token.revoked` (`label`)

## BS6: Submission tracker and bench dashboard

No new tables. Migration 0013 adds the submission milestones and `followed_up_at` (above),
filled for existing rows from their current status, and `lookup_bench_sales_agencies()`
(SECURITY DEFINER, returns `agency_ids uuid[]`): every agency that hasn't switched Bench
Sales off, for the weekly email.

## C4: Candidate outreach

Migration 0014. Every new table has `agency_id`, row-level security and composite
same-agency foreign keys.

### agencies (new column)

| Column | Type | Notes |
|---|---|---|
| sms_from_number | varchar(20) | The agency's Twilio number, E.164. Unique: an incoming text is routed to the agency by it |

Outreach settings live in `agencies.settings["outreach"]`:
- `postal_address`, required before any email;
- `quiet_start_hour` / `quiet_end_hour`, default 8 and 20;
- `daily_limit` / `weekly_limit`, default 2 and 4.

### matches (new columns)

| Column | Type | Notes |
|---|---|---|
| response | varchar(20) | The candidate's latest classified reply about this job: interested, not_interested, question, wrong_number, opt_out |
| responded_at | timestamptz | |

### agency_sms_numbers

Every number an agency has texted from: `number` (varchar(20), globally unique) and
`released_at` (when it switched to another; it still routes replies to this agency).

### message_templates

| Column | Type | Notes |
|---|---|---|
| name | varchar(100) | |
| channel | varchar(10) | sms, email |
| subject | varchar(200) | email only (check) |
| body | text | `{{first_name}}`, `{{job_title}}`, `{{rate}}`, `{{location}}`, `{{recruiter_name}}`, `{{agency_name}}`, `{{personal_note}}` |
| is_default | boolean | one per channel, kept by the service |
| archived_at | timestamptz | |
| created_by_user_id | uuid | |

### outreach_batches

One "contact top N": `job_id`, `requested_by_user_id`, `channel_mode` (auto, sms, email),
`personalize`, `requested_count`, `queued_count`, and `skipped`, a JSONB list of
`{candidate_id, reason}`.

### outreach_threads

| Column | Type | Notes |
|---|---|---|
| channel | varchar(10) | |
| address | varchar(320) | E.164 number or lowercase email; unique per agency and channel |
| candidate_id | uuid | null for an unknown sender |
| owner_user_id | uuid | the recruiter who last wrote |
| public_token | varchar(32) | unsubscribe links; globally unique |
| last_message_at, last_inbound_at | timestamptz | |
| unread_count | integer | |
| needs_reply | boolean | set by interested, question and other replies |
| last_label | varchar(20) | |

### outreach_messages

| Column | Type | Notes |
|---|---|---|
| thread_id | uuid | |
| candidate_id, job_id, batch_id, template_id, sent_by_user_id | uuid | |
| channel, direction, kind | varchar | kind: outreach (counts toward limits), reply (within 24 h of theirs), inbound |
| status | varchar(20) | scheduled, queued, sending, sent, delivered, failed, blocked, received |
| block_reason | varchar(30) | set exactly when blocked |
| subject, body | | the body as sent, with the AI line and compliance text |
| personalize, personalized, prompt_id, model | | the AI line |
| to_address, from_address, provider_message_id | | |
| reply_token | varchar(32) | email only; replies go to `reply+<token>@`; globally unique |
| (index) | | `(agency_id, provider_message_id)` is unique for inbound messages, so a retried webhook is stored once |
| send_after | timestamptz | required when scheduled |
| sent_at, delivered_at, error | | |
| label, label_confidence, label_source, label_reason | | inbound only; source: keyword, ai, rules, recruiter |

### contact_suppressions

`channel`, `address`, `cleared_candidate_ids` (uuid[]: whose consent this block cleared;
a recruiter's correction restores only theirs), and `reason`:
- stop;
- opt_out_reply;
- unsubscribe;
- wrong_number;
- carrier.

`message_id` is the message that asked for it. A suppression is active until `lifted_at`;
one active row per agency, channel and address.

### Lookup functions (SECURITY DEFINER)

- `lookup_sms_number(number)` returns the agency for an incoming text, from
  `agency_sms_numbers`, so old numbers keep routing.
- `lookup_reply_address(token)` and `lookup_outreach_link(token)` return the agency and the
  message or thread.
- `lookup_outreach_due(now, limit)` returns held texts that are due, and messages whose send
  task was lost, across agencies. It skips agencies with `recruitment_enabled = false` (0017).

Actions logged in C4:
- `outreach_batch.created`.
- `outreach_message.queued`, `.sending`, `.sent`, `.failed`, `.blocked`, `.scheduled`,
  `.released`, `.requeued`, `.received`, `.classified` and delivery updates.
- `outreach_thread.read`, `contact.opted_out`, `contact.opted_in`.
- `message_template.created`, `.updated`, `.archived` and
  `agency.outreach_settings_updated`.

## C5: AI pre-screen

Migration 0015. Both tables have `agency_id`, row-level security and composite same-agency
foreign keys.

Pre-screen settings live in `agencies.settings["prescreen"]`:
- `auto_send` (default true): send the link when a reply is labelled interested;
- `questions`: up to 5 of the agency's own questions, asked before the right to represent;
- `rate_tolerance_pct` (default 15): a rate this far above the job's max knocks out;
- `knockout_no_work_auth` (default true), `knockout_sponsorship` (default false);
- `link_days` (default 7).

### prescreens

| Column | Type | Notes |
|---|---|---|
| job_id, candidate_id | uuid | one `active` row per agency, candidate and job (partial unique index) |
| thread_id | uuid | the conversation the link goes out in |
| source_message_id, link_message_id | uuid | the interested reply, and the outreach message carrying the link |
| token | varchar(32) | 128 random bits; the public page's only key; globally unique |
| status | varchar(20) | active, completed, knocked_out, declined, expired, cancelled (link blocked) |
| expires_at | timestamptz | |
| questions | jsonb | the script: `[{key, kind, text, skill, options}]` |
| answers | jsonb | `{key: {text, value, follow_ups, rating?, evidence?, concern?}}`; `pending` while a follow-up is out |
| current_index | integer | the question being asked |
| fit_score | integer | 0-100 (check), set when the screen closes |
| red_flags, summary, knockouts | jsonb | lists of strings; the summary is 5 lines |
| block_reason | varchar(30) | why the link wasn't sent: an outreach block reason, or `error` when the link task failed |
| prompt_id, model | | the AI that wrote the skill questions; null when the template did |
| started_at, completed_at | timestamptz | |

### prescreen_turns

The transcript: `prescreen_id`, `position` (unique per screen, so the order is exact), `role`
(assistant, candidate), `question_key` and `body`.

### Lookup function (SECURITY DEFINER)

`lookup_prescreen_link(token)` returns the agency and screen for the public page.

Actions logged in C5:
- `prescreen.created`, `.link_queued`, `.link_blocked`, `.link_failed`, `.answered`, `.completed`,
  `.knocked_out`, `.declined`, `.expired`;
- `agency.prescreen_settings_updated`.

## C6: Submittal pack and approval queue

Migration 0016. A submittal is a BS5 `submissions` row with a pack; no parallel table.

On `submissions`:
- `status` adds `pending_approval` (a client submittal waiting for approval; nothing sent yet).
- `duplicate_window_days` (integer, null): rule 18's look-back for this submission, copied from
  the agency's setting when the pack is made; null (BS5) looks at every submission.
- `time_to_submit_seconds` (integer, null): `job.received_at` to `applied_at`, stored by
  `mark_applied()` when any submission goes out.

On `submission_emails`, `resume_kind` adds `submittal` (the pack's PDF was attached).

Submittal settings live in `agencies.settings["submittal"]`: `duplicate_window_days`
(default 30, 1-365).

### submittal_packs

`agency_id`, row-level security and composite same-agency foreign keys.

| Column | Type | Notes |
|---|---|---|
| submission_id | uuid | unique: one pack per submission |
| resume_content | jsonb | BS4's tailored-content shape, contact details stripped |
| resume_source | varchar(20) | `tailored` (BS4's approved resume) or `base` (reordered only) |
| writeup | jsonb | `{fit: [{text, sources, origin}], skills: [{skill, kind, found, evidence}], rate, availability, work_auth: {text, source} or null, screening: {score, highlights, red_flags, completed_at} or null}` |
| blocked | jsonb | AI fit lines the grounding check refused: `[{text, reason}]` |
| mode | varchar(10) | `ai`, `rules` |
| warning, prompt_id, model | | why it fell back to rules; the AI that wrote the fit lines |
| generation_ms | integer | how long building the pack took (CHECK >= 0) |
| generated_at | timestamptz | |
| created_by_user_id, edited_by_user_id, approved_by_user_id | uuid | |
| edited_at, approved_at | timestamptz | an edit clears the approval |
| delivery | varchar(10) | `email`, `download`; set exactly when approved (CHECK) |
| decision_note | text | why it was rejected in the queue |

Actions logged in C6:
- `submittal.created`, `.regenerated`, `.edited`, `.approved`, `.rejected`;
- then BS5's `submission.email_queued`, `.email_sent`, `.applied`, `.status_changed`;
- `agency.submittal_settings_updated`.

## R1: Pilot readiness

Migration 0019.

### password_resets

A one-time link an owner or admin makes for a teammate who can't sign in (shown to the admin,
never emailed). `agency_id`, row-level security and composite same-agency foreign keys.

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | same-agency FK → users |
| token_nonce | varchar(32) | random; the link token is HMAC(SECRET_KEY, id + nonce), as for invites |
| token_hash | varchar(64) | SHA-256 of the link token; unique; the token isn't stored |
| expires_at | timestamptz | 24 hours after it was made |
| used_at | timestamptz | set when the password is set; a used link never works again |
| created_by_user_id | uuid | same-agency FK → users |

A partial unique index (`uq_password_resets_open_user`) allows one unused link per user; making
another rotates it. `lookup_password_reset(token_hash)` (SECURITY DEFINER) returns the reset and
agency for the public page.

### candidates (new columns)

The evidence for the last SMS consent given. Set whenever `sms_opt_in` becomes true; an
opt-out clears `sms_opt_in` but keeps these. Resume parsing never sets consent.

| Column | Type | Notes |
|---|---|---|
| sms_consent_source | varchar(20) | `csv_import` (attested at import), `manual` (a recruiter), `inbound_text` (texted START), `api` (reserved) |
| sms_consent_at | timestamptz | |
| sms_consent_by_user_id | uuid | same-agency FK → users; the importer or editor, null for a text |

Deleting a candidate (owners and admins) removes the row and everything hanging off it;
`contact_suppressions` rows stay (their `message_id` is cleared) so STOP and unsubscribes keep
being honored. Anonymising blanks the identifying fields and resume text instead.

Actions logged in R1:
- `user.password_changed`, `.deactivated`, `.reactivated`, `.password_reset_created`,
  `.password_reset`;
- `candidate.exported`, `.deleted` (counts only, no PII), `.anonymised`;
- `import.started` carries `sms_consent_attested` when an SMS opt-in column was mapped.

## C7: Recruiting KPIs

Migration 0018. No tables: every number is a query over `matches`, `outreach_messages`,
`prescreens`, `submissions`, `job_orders` and `activities`.

### Lookup function
- `lookup_recruitment_agencies()`: SECURITY DEFINER, returns the agencies with Recruitment on,
  for the weekly digest beat.

The one new activity action is `analytics.weekly_digest_sent` (one per owner and week).

## C8: Interview scheduling

Migration 0024. Five tables, all `agency_id`-scoped with row-level security and composite
same-agency foreign keys.

### calendar_connections
One per user: `user_id` (unique), `provider` (`google`, `microsoft`, `ics_email`),
`account_email`, `calendar_id`, `refresh_token_encrypted` and `access_token_encrypted`
(`core/secrets.py`, never returned by the API), `status` and `last_error`.

### interview_offers
The token link a candidate opens. `submission_id`, `job_id`, `candidate_id`,
`created_by_user_id`, `token` (random, 32 chars), `status`, `interview_type`
(`phone`, `video`, `onsite`), `duration_minutes`, `timezone`, `meeting_link`, `location`,
`notes`, `client_contact_name`, `client_contact_email`, `thread_id`, `link_message_id`,
`link_channel`, `link_block_reason` (why the link was not sent) and `other_times_note`.

### interview_slots
The times offered: `offer_id`, `job_id`, `status`.

### interviews
The booked interview: `submission_id`, `job_id`, `candidate_id`, `offer_id`, `slot_id`,
`recruiter_user_id`, `status`, `interview_type`, `timezone`, `meeting_link`, `location`,
`notes`, the client contact, `uid` and `sequence` (the iCalendar identity, so a reschedule
updates the same event), `booked_by`, `calendar_provider`, `calendar_event_id`,
`calendar_synced_sequence`, `calendar_error`, `cancelled_by`, `cancel_reason` and
`outcome_by_user_id`.

### interview_notices
One row per notice actually sent, unique on (`interview_id`, `kind`, `audience`, `sequence`),
so a reminder goes out once: `channel`, `address`, `status`, `detail` and `outreach_message_id`.

### Lookup functions
- `lookup_interview_link(p_token)`: SECURITY DEFINER, finds the offer and agency for the public
  `/schedule/{token}` page, which has no session.
- `lookup_interview_due(p_now, p_limit)`: SECURITY DEFINER, the interviews whose 24 h or 1 h
  reminder is due, for the `scheduling.dispatch` beat.

`outreach_messages.kind` gains `service`, for the booking and reminder messages.

## C9: Follow-up nudges

Migration 0020. Tables `nudge_rules`, `nudge_steps`, `follow_ups` and `placements`.

### nudge_rules
One row per agency and `trigger` (no reply, pre-screen not started, start confirm, start
check-in, client follow-up, ghosting risk), created on first read: `enabled`, `delay_hours`,
`max_repeats`, `repeat_hours`, `channel`, `subject`, `body`, `active_since` and
`updated_by_user_id`.

### nudge_steps
The ledger, unique on (`agency_id`, `rule_id`, `subject_id`, `step`): `candidate_id`, `job_id`,
`status` (sent, `skipped`, `cancelled`), `reason`, `due_at`, `fired_at` and `message_id`.

### follow_ups
Recruiter work items, never messages: `kind`, `status`, `step_id`, `candidate_id`, `job_id`,
`submission_id`, `assigned_user_id`, `reason`, `due_at`, `snoozed_until`, `resolved_at`,
`resolved_by_user_id` and `resolution`.

### placements
One per submission: `start_date`, `end_date`, `bill_rate`, `pay_rate`, `rate_unit` and
`created_by_user_id`.

### Lookup function
- `lookup_nudge_agencies()`: SECURITY DEFINER, the agencies the `nudges.evaluate` beat runs for.

## C10: Candidate reactivation

Migration 0021. The data model, matching hooks, service, recruiter routes and the public response
page are built; see the architecture notes.

### reactivation_campaigns
`name`, `months` (1–60, how stale a candidate must be), `channel_mode`, `sms_body`,
`email_subject`, `email_body`, `batch_size` (1–50), `status` (default `draft`),
`created_by_user_id` and `closed_at`.

### reactivation_recipients
One per campaign and candidate: `message_id`, `token` (random, 32 chars), `channel`,
`best_score`, `expires_at`, `opened_at`, `replied_at`, `response` (`open`, `not_looking`,
`opted_out`), `responded_at` and `snoozed_until`.

### reactivation_changes
What an answer would change on the candidate: `recipient_id`, `candidate_id`, `message_id`,
`field`, `old_value` and `new_value` (jsonb), `source`, `confidence` (0–1), `evidence` (the
words of the reply), `status`, `decided_by_user_id` and `decided_at`.

### Lookup function
- `lookup_reactivation_link(p_token)`: SECURITY DEFINER, for the public reply page.

`match_runs.trigger` gains `candidate_open`, and `matches.source` gains `reactivation`.

## C11: ATS integrations

Migration 0022. Tables `ats_connections`, `ats_runs` and `ats_external_links`.

### ats_connections
`provider` (`bullhorn`, `ceipal`, `jobdiva`), config, `secret_encrypted` (`core/secrets.py`,
never returned), the sync cursor, `status`, `last_run_at` and `last_error`.

### ats_runs
One per sync: `connection_id`, `started_at`, `finished_at`, `pulled_count`, `pushed_count`,
`error_count` and `error_log` (jsonb; a bad record is logged and does not stop the run).

### ats_external_links
`connection_id`, `provider`, `entity_type`, `local_id`, `external_id`,
`last_external_hash` (so an unchanged record is skipped) and `synced_at`.

## C12: Billing, branding and onboarding

Migration 0023. Tables `billing_accounts`, `usage_counters` and `billing_events`.

### billing_accounts
One per agency: `stripe_customer_id`, `stripe_subscription_id`, `status`, `plan`, `seats`,
`trial_ends_at`, `current_period_start`, `current_period_end`, `cancel_at_period_end` and
`last_event_at`.

### usage_counters
Per agency, `metric` and `period_start`: `used` and `soft_warned_at` (the 80% owner warning).

### billing_events
`stripe_event_id` (unique) and `type`, so each Stripe webhook event is handled once, with
`applied`.

Branding and the onboarding checklist add no tables: they live in `agencies.settings`.

## C13: Hardening

Migrations 0025–0027. No change to the tables above.

### ai_calls (0027)
One row per model call. Tenant-scoped with row-level security. Columns: `prompt`, `model`,
`status` (`ok` or the error class), `input_sha256`, `output_sha256` (null on failure), `request_id`,
`input_tokens`, `output_tokens`, `latency_ms`. It holds no prompt or output text. Exempt from the
activity-log guard, because the row is itself the record.

### Lookup function (0025)
- `lookup_all_agencies()`: SECURITY DEFINER, returns every agency id, for the retention sweep.

### Scoped function (0026)
- `strip_candidate_activity_meta(agency, candidate)`: SECURITY DEFINER. Clears the metadata of one
  candidate's activity rows, except the `candidate.anonymised` row. The app role gets EXECUTE on this
  function only; it has no UPDATE on `activities` (foundation).

### Settings
- `agencies.settings["retention"]` = `{"anonymise_after_months": int}`. Read and set through
  `GET`/`PUT /agency/retention` (owners and admins).

## Intake gate (BS8)

### gate_decisions (0034)
One row per posting the gate did not let through. In observe mode these are the postings it
would have blocked (status `observed`), and they are ingested anyway. Tenant-scoped with
row-level security. Columns: `source_id` and `raw_posting_id` (same-agency FKs), `fingerprint`
(varchar 64), `reason` (`stale`, `not_us`, `w2_only`, `no_third_party`, `duplicate`,
`empty_bench`, `no_bench_fit`), `status` (`observed`, `rejected` or `held`), `mode` (`observe`
or `enforce`), `decided_at`, and `expires_at` (decided plus `GATE_REJECT_TTL_DAYS`). `UNIQUE
(agency_id, raw_posting_id)`. Holds no posting text.

### source_daily_stats (0034)
One row per agency, source and day: `evaluated`, `passed`, `rejected` (jsonb, reason to count),
`est_cost_micros`, `soft_warned_at`, `hard_stopped_at` (the last two are reserved for BS9a and not written yet).
`UNIQUE (agency_id, source_id, day)`. Counts only.

### Columns added by 0034
- `job_orders.gate_fingerprint` varchar(64), null. The posting's duplicate key (title, end client,
  city/state, sorted skills). Indexed with `agency_id`. Null on requirements made before the gate
  and on pastes.
- `raw_postings.text_cleared_at` timestamptz, null. Set when the gate cleared the posting's text.
  Ingest never makes a requirement from such a row.

### Settings
`agencies.settings["bench_gate"]`: `mode` (`observe` by default), `max_age_hours` (72),
`skill_overlap_pct` (50), `hold_on_empty_bench` (true). Read and changed through
`GET` and `PATCH /requirements/gate/settings`; every change writes a
`requirement.gate_settings_changed` activity row.

## Migrations 0028 to 0033

### 0028: vendor_contacts
One per requirement (`UNIQUE (agency_id, job_id)`): `status` (`not_contacted`, `emailed`, `replied`,
`confirmed_open`), `sent_subject`, `sent_body`, `emailed_at`, `reply_note`, `replied_at`,
`confirmed_at` and `confirmed_by_user_id`. Its CHECKs tie `confirmed_at` to `confirmed_open` and
`emailed_at` to any status past `not_contacted`. RLS on. Apply is locked until it is confirmed.

### 0029: consultant_confirmations
One per requirement and consultant (`UNIQUE (agency_id, job_id, candidate_id)`): a 32-hex
`token` (unique, format CHECK), four answers `location`, `work_type`, `pay_rate` and `availability`
(`yes`, `no` or `negotiating`), `notes` (max 1000), `sent_at`, `answered_at` and
`created_by_user_id`. RLS on. Adds the SECURITY DEFINER `lookup_confirmation_link(p_token)`, which
returns the agency id and confirmation id for `/confirm/{token}`.

### 0030: sources adapter and provider
No table. Widens the `sources` CHECK constraints: adapter `public_site` and provider `scrapling`
are allowed. The downgrade fails while any source uses them.

### 0031: raw_postings.ingest_failed_at
Adds `raw_postings.ingest_failed_at` (timestamptz, null). Set when a posting fails to become a
requirement; ingest skips such rows.

### 0032: users.session_version
Adds `users.session_version` (integer, default 0, not null). Bumped to end every older session.

### 0033: users MFA columns
Adds `users.mfa_secret` (bytea, encrypted TOTP secret), `mfa_enabled_at` (timestamptz) and
`mfa_last_step` (bigint, the last time step used). See the users table above.
