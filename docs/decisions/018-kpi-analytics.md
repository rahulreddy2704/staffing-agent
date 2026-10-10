# 018: KPIs are queries over the rows and the activity log, not stored metrics (C7)

**Status:** accepted (C7, 2026-10-10).

## Decisions

### Nothing is stored

Every number is a query over the core rows (`matches`, `outreach_messages`, `prescreens`,
`submissions`, `job_orders`) and `activities`. No metrics table, no rollups. A number moves the
moment the work does, and there is nothing to backfill or drift.

- The activity log supplies **who did the work** (the work-done table: `actor_user_id` and
  the action) and a recruiter's manual contacts (`match.contacted`).
- The core row supplies **when a stage was reached and for which candidate, job, channel and
  template**: the row keeps them, an activity's metadata may not. `submissions.interviewed_at`
  and `placed_at` also keep the first time a stage was reached, so an interview that ended in
  a rejection still counts (BS6's milestones).

### The funnel counts events in the range, not a cohort

Each stage is the number of distinct candidate and job pairs with an event in the range, as the
plan words it. A candidate matched last month who replied this week counts under Replied only.
So a stage can be larger than the one before it, and the page shows "x% of previous" only when
it isn't; the CSV column is "Ratio to the stage before" and may exceed 100.

### One definition of "recruiter"

The job order's owner, the recruiter responsible for the job: it is what the recruiter filter,
the per-recruiter table and "my jobs" mean, and what C6's approval rule uses. The submittals
table credits the owner, falling back to whoever made the submittal when a job has no owner
(then "Unassigned" only when neither is known). The work-done table is about what a person did,
so its recruiter filter is the actor.

### Definitions that are easy to get wrong

- **Contacted**: an outreach-kind message sent or delivered, or a `match.contacted` activity.
  `matches.contacted_at` is not used: every send stamps it (replies and the pre-screen link
  included) and it keeps only the latest, so it would count a pair whose only outreach was long
  ago. Tests drive the real reply and pre-screen link paths to prove it.
- **Replied**: an inbound message with a job and a candidate, unless the classifier read it as
  an opt-out or a wrong number (those end the conversation). An unread one counts.
- **Screened**: a completed pre-screen. Knocked out, declined and expired ones are not.
- **Matched** is `matches.created_at`. A re-run removes undecided matches that drop out of the
  ranking, so a past range's Matched count can shrink.
- **Counts of submittals are labelled, not unified.** The funnel counts pairs; time to submit
  counts sent submittals that have a clock (`time_to_submit_seconds`; older rows may lack it,
  and they still count as Submitted); the per-recruiter table counts each send. They differ only
  when a withdrawn pair was sent again.
- **Response rate** is per (candidate, job, channel): the share with a reply on the same channel
  after the first send in the range. A reply after the range counts, so a range's rate can rise
  later.
- **Jobs with no submittal** is a current list (draft and active jobs received over 24 hours ago,
  nothing sent), so the date range doesn't apply; "my jobs" and "my queue" are current too.

### Every route is Recruitment-gated

`recruitment_only` on the router (ADR 017), the router is in the recruiting route inventory
test, and the web page sits under `RecruitingGate`. The agency view and its CSV need an owner or
admin; a recruiter gets their own view, and only an owner or admin can ask for someone else's.

### The weekly email: once per owner and week

Monday 13:00 UTC, the bench email's clock, for agencies with Recruitment on, last full
Monday-to-Sunday week. An agency with no activity that week gets nothing, and a person with none
is left out of the lists. Each owner's send is recorded as an `analytics.weekly_digest_sent`
activity on the user (week in the metadata); the check and the send run under a Postgres advisory
lock per agency and week, so two workers can't both send (a test with two threads and a slow
sender proves it). A temporary mail failure (`EmailDeliveryError`) doesn't stop the other owners
or agencies: the sends that worked are recorded, then the error is raised and the Celery task
retries, mailing only the owners who still lack the week. A refused address is logged and doesn't
trigger a retry. **Known gap:** a crash after a message left and before its record committed mails
that owner again on the retry.

## Data model

No new tables or columns, so nothing to enable row-level security on.

Migration `0018_analytics` (down_revision `0017`) adds one SECURITY DEFINER lookup function,
`lookup_recruitment_agencies() RETURNS TABLE (agency_ids uuid[])`: every agency whose
`settings.recruitment_enabled` is not false (a missing setting means on). It exists because the
weekly email must find the agencies before it can open a tenant session, and the bench email's
function (`lookup_bench_sales_agencies`, migration 0013) is keyed on Bench Sales. Other
components that need "agencies with Recruitment on" (C9, C10) can reuse it instead of adding
their own. Downgrade drops it.

**No index was added.** The dashboard was measured with 10,000 logged actions and the rows they
describe (300 jobs, 3,000 candidates and matches, 5,200 messages, 800 screens, 700 submittals):
every page loads in 0.1 to 0.35 s (agency and recruiter view, 30 days and a year). At ten times
that (100,000 actions, 52,000 messages) the slowest load was 0.6 s, so an index on
`outreach_messages (agency_id, sent_at)` and `matches (agency_id, created_at)` is the next step
if an agency grows past it, not before (`tests/modules/analytics/test_scale.py`,
`ANALYTICS_SCALE=10`).

## Architecture

`app/modules/analytics` is read-only: `filters.py` turns the query parameters into a range and
the job conditions every query shares; `metrics.py` and `queue.py` hold the queries (the funnel
as one `SELECT DISTINCT candidate_id, job_id` per stage, counted), `service.py` composes the two
views, `exports.py` renders each table as CSV from the same view the page shows (a long list is
cut at 100 rows on the page and complete in the CSV), `digest.py` and `tasks.py` send the weekly
email through the bench email's sender. `router.py` is HTTP only. The web page `/analytics`
(server component, filters as a GET form so a link is the state) shows the agency view to owners
and admins and the recruiter view to everyone else, with CSS bars and no chart library.

## Known limits (accepted)

- **The funnel and rate queries are scoped by row-level security, not by the ORM tenant guard.**
  They wrap ORM selects in subqueries and a UNION, which the tenant session's statement hook may
  not rewrite. The app role is not a table owner and RLS is on, so another agency's rows are never
  visible (tested with a second agency); a future change that connects as a role that bypasses
  RLS would break this, like every other read.
- A recruiter who owns no job still appears (with zeros) in the per-recruiter table when active,
  and a former employee appears only for the weeks they have submittals.
- The date range is UTC days; weeks start on Monday (UTC).
- A job with no owner and no submittal creator shows as "Unassigned".
