# 007: Consultant bench fields (BS0)

**Status:** accepted (BS0, 2026-09-29).

## Decisions

### The bench is a flag on candidates, not a new table

A bench consultant is a candidate with `is_bench` set, plus bench columns on `candidates`. The
agency already has the person's resume, skills, contact details, dedupe keys and embedding. A
second table would copy them, or need a join on every bench query. Leaving the bench keeps the
row and its history, so a consultant who comes back starts with everything on file.

### The visa reuses `work_authorization`

- The plan's `visa_type` is the same fact as C1's `work_authorization`, so it stays one column.
  The C3 filters, matching and the profile all read it.
- BS0 adds `stem_opt_ead`, because bench teams market STEM OPT separately from OPT (a longer
  runway, and E-Verify employers only).
- The migration recreates the CHECK constraints on `candidates` and `job_orders`. The downgrade
  maps `stem_opt_ead` back to `opt_ead`.
- `visa_expiry` is new.

### Target rates are separate from `rate_expectation`

C1's `rate_expectation` is one number, often from a resume or an ATS export. A bench target is
a range the agency agrees with the consultant, in a stated unit, and it changes during marketing.
Keeping both lets a recruiter set a target without rewriting what the candidate asked for.
A range without a unit is per hour.

### Placed on the bench means placed

The user chose to keep the two statuses in sync:
- setting bench status `placed` makes the candidate `placed`, so C3 stops matching them;
- moving from `placed` back to any other bench status makes them `active`;
- `do_not_use` is never overwritten.

Days on bench is null for a placed consultant, and placed consultants sort last.

### Unknown stays unknown

- `relocation_ok` is `true`, `false` or null. `remote_only` defaults to false. The parser sets
  it only to true, because a resume that doesn't mention remote work isn't asking for onsite.
- The parser keeps a relocation or remote answer only with the sentence that states it, and a
  preferred location only if the place appears in the text (rule 6).
- BS3's hard filters (rule 17) decide what an unknown visa or tax term means for a requirement.
  BS0 only stores what's known.

### Bench Sales is on by default, with a switch

The user chose to show the section for every agency, with a switch for owners and admins
(`agencies.settings.bench_sales_enabled`, default true). An agency without a bench team hides
it. The switch hides the UI only: the data and endpoints stay, so turning it back on loses
nothing, and the bench fields don't depend on it.

### Membership changes go through one function

`bench/membership.py` `set_membership()` is used by both the candidate edit and the bulk actions.
It sets the defaults, keeps the statuses in sync and logs one activity per change:
- `candidate.bench_added`;
- `candidate.bench_removed`;
- `candidate.bench_status_changed`.

The timeline then shows "Added to the bench as marketing" rather than a generic field edit.
Bulk actions lock their rows in id order (`FOR UPDATE`), so two recruiters updating overlapping
selections can't deadlock.

## Deferred

| Item | Why it can wait | Where |
|---|---|---|
| Visa expiry reminders | The UI flags expiry within 60 days; the plan has no alert for it yet | Later, with BS6's alerts |
| Hard filters on visa and tax terms against requirements | Needs requirements (BS2 extracts their terms) | BS3 |
| Structured locations (city and state, radius) | Stored as written; BS3's relocation and remote filters read them | BS3 or later |
| Per-owner bench reports and days-on-bench analytics | That's the bench dashboard | BS6 |
| Bench history (every stint, not just the current one) | The activity log keeps each join and departure | Later |
