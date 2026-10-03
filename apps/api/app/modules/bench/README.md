# bench module

The bench: consultants the agency markets to C2C requirements while they're between projects
(BS0). A bench consultant is a candidate with `is_bench` set. The bench fields live on
`candidates`, so C1's profile, parsing, dedupe and search keep working on the same row.

- `membership.py`: joining, leaving, and status changes. The candidate edit and the bulk
  actions both use it.
- `service.py`: the bench list (filters, counts per status, days on bench) and bulk actions.
- `router.py`: HTTP only.

## Fields (on `candidates`)

| Field | What |
|---|---|
| `is_bench`, `bench_status` | `on_bench`, `marketing`, `submitted`, `interviewing`, `placed`, `paused`. A status is set exactly when the consultant is on the bench (CHECK) |
| `bench_since` | the date they joined the bench; today by default. It can't be in the future |
| `work_authorization` | C1's field, which is also the visa. BS0 adds `stem_opt_ead` |
| `visa_expiry` | the UI warns 60 days ahead |
| `target_rate_min`, `target_rate_max`, `target_rate_unit` | what they'll work for (per hour by default). Kept apart from C1's `rate_expectation` |
| `tax_terms_ok` | any of `c2c`, `w2`, `1099` |
| `relocation_ok` | `true`, `false` or unknown (null) |
| `preferred_locations`, `remote_only` | up to 10 places, as written |
| `marketing_owner_user_id` | the teammate marketing them; must be an active user |

`days_on_bench` is computed (today minus `bench_since`, in UTC). It's null for a placed
consultant, whose bench days are over.

## Rules

- **Joining.** Joining sets a status (`on_bench` unless one is given) and `bench_since` (today
  unless one is given). Leaving clears both. The visa, rates and preferences stay on the profile.
- **Placed on the bench means placed.** Setting `placed` also makes the candidate `placed`, so
  matching stops offering them. Moving from `placed` to another status makes them `active` again.
  `do_not_use` is never changed.
- **Status and owner changes need the bench.** Bulk status and owner changes skip anyone not on
  the bench and count them as `unchanged`.
- **Activities (rule 2).**
  - Each join, departure and status change logs its own activity: `candidate.bench_added`
    (`status`), `candidate.bench_removed` (`from`), `candidate.bench_status_changed`
    (`from`, `to`).
  - Other field edits log `candidate.updated` (`fields`), and bulk owner changes add
    `via: "bench"`.
- **The switch.** Agencies can turn Bench Sales off (`PATCH /agency/settings`
  `{bench_sales_enabled}`, owners and admins, logged as `agency.settings_updated`). That only
  hides the section in the UI: the data and the endpoints stay.

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/bench` | signed in | Query: `q`, `status` (repeatable), `visa` (repeatable), `owner` (`me`, `unassigned` or a user id), `tax_term`, `remote_only`, `min_days`, `sort` (`days`: longest first with placed last, `name`, `updated`), `limit`, `offset`. Returns `{items, total, counts}`. `counts` is per status, ignoring the `status` filter, for the tabs |
| POST | `/bench/actions` | signed in | `{action: add \| remove \| set_status \| assign_owner, candidate_ids (1–200), bench_status?, marketing_owner_user_id?}` → `{updated, unchanged, not_found}`. One activity per consultant changed |
| PATCH | `/candidates/{id}` | signed in | The bench fields, alongside C1's. `is_bench: true` with an optional `bench_status` and `bench_since` joins; `is_bench: false` leaves |
| GET | `/candidates?bench=true\|false` | signed in | C1's list, filtered by bench membership (the "Add consultants" picker uses `false`) |
| PATCH | `/agency/settings` | owner, admin | `{bench_sales_enabled}` |

## Parsing (C1, prompt `resume_parse@v2`)

- The resume parser now reads `stem_opt_ead` and three preferences, each only when the resume
  states it:
  - `relocation_ok` (with the sentence that says so);
  - `remote_only` (true only; not saying so isn't "false");
  - `preferred_locations` (each place must appear in the text).
- Grounding drops any value it can't find in the resume (rule 6).
- A recruiter's edits win over later parses (`edited_fields`), as for every C1 field.

## Demo data

`scripts/seed_bench.py` (run by `scripts/seed.py`) puts 40 of each demo agency's active
candidates on the bench, through `update_candidate`, so validation and activities run as in the
app. The mix is mostly H-1B and OPT, with $45–95/hr rates, every status, bench dates 1–120 days
ago and an owner from the team. It uses a fixed seed and skips an agency that already has a
bench.

## Dashboard and weekly email (BS6)

- `dashboard.py` builds `GET /bench/dashboard?days=7|14|30` (and `/bench/dashboard.csv`, a
  row per consultant). On the bench means bench status on bench, marketing, submitted or
  interviewing. Submissions count when they went out (`applied_at`); the funnel uses the
  submission milestones, so an interview that ended in a rejection still counts. "Per
  consultant per day" divides only the bench consultants' own submissions. The alert lists
  consultants being marketed for 3+ days with no submission in the last 3. Days are UTC dates.
  No bench cost: the user left it out (there's no cost data).
- `digest.py` (task `bench.weekly_digest`, Mondays 13:00 UTC) emails each agency's owners the
  last 7 days. Agencies come from `lookup_bench_sales_agencies()`; one with nobody on the
  bench and nothing sent gets no email. Logs `bench.weekly_digest_sent`.
- Measured: 0.11 s for 200 consultants, 2,000 requirements and 3,000 submissions.

## Tests

`tests/modules/bench/`:
- `test_bench_fields.py`: the candidate edit, defaults, validation, placed sync and activities.
- `test_bench_list.py`: filters, sorts, counts and days on bench.
- `test_bench_actions.py`: bulk actions, skipped rows, agency isolation, and the Bench Sales
  switch (a recruiter gets 403).

`tests/modules/candidates/test_parsing_preferences.py` covers the parser's new fields.

Decisions: [ADR 007](../../../../../docs/decisions/007-bench.md).
