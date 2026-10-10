# analytics module

The recruiting KPIs (C7): where time goes, who submits, which jobs are stuck. Nothing is stored:
every number is a query over the core rows (matches, outreach messages, pre-screens,
submissions, job orders) and the activity log, so it moves the moment the work does. See
[ADR 018](../../../../../docs/decisions/018-kpi-analytics.md).

Everything here is the **Recruitment** side: the router carries `recruitment_only`, so a
`bench_sales` user and an agency with Recruitment off get 403 on every route. Only client job
orders count; a vendor requirement is Bench Sales'.

## Views

- **Agency** (owners and admins): funnel; time to submit (median, fastest, slowest, share within
  30 minutes, weekly trend); submittals per recruiter per week; response rate by channel and by
  template; jobs with no submittal 24 hours after they arrived; work done per person.
- **Recruiter** (any recruiting user): my open jobs with their funnel counts; my queue
  (submittals waiting for approval, replies to answer, matches to review); my funnel, time to
  submit, response rate and work done. An owner or admin can open anyone's with `recruiter_id`.

## Filters (every endpoint)

`from`, `to` (UTC days, both included; default the last 30 days; at most 366 days, between 2000
and 2100), `recruiter_id`, `client_id`, `job_id`. The recruiter is the job order's owner. The
work-done table counts what a person did, so there the recruiter is the actor.

The current-state lists (jobs with no submittal, my jobs, my queue) ignore the date range: they
are what is true now. The client and job filters still narrow them.

## Definitions

Each funnel stage is the number of distinct candidate and job pairs with an event **in the
range** (not a cohort), so a stage can be larger than the one before it.

| Stage | Event |
|---|---|
| Matched | `matches.created_at` |
| Contacted | an outreach-kind message sent or delivered (`sent_at`), or a `match.contacted` activity (a call) |
| Replied | an inbound message about the job, unless it was read as an opt-out or a wrong number |
| Screened | a completed pre-screen (`completed_at`) |
| Submitted | `submissions.applied_at` (a withdrawn submittal that went out still counts) |
| Interview | `submissions.interviewed_at` |
| Start | `submissions.placed_at` |

- **Time to submit**: `submissions.time_to_submit_seconds` (job `received_at` to the send, stamped
  by C6), for submittals sent in the range. Rows without it are counted as submitted but not in
  the median.
- **Response rate**: of the (candidate, job, channel) groups texted or emailed in the range, the
  share with a reply on the same channel after the first send; a reply after the range counts.
  By template, the same per (candidate, job, channel, template).
- **Per recruiter**: the job's owner; the person who made the submittal when the job has no
  owner; "Unassigned" when neither is known.
- **Work done**: `outreach_message.queued`, `match.shortlisted` / `rejected` / `contacted`,
  `submittal.created` / `regenerated`, `submittal.approved` by a user, on client jobs.

## Endpoints (under `/api/v1/analytics`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/dashboard` | owner, admin | The agency view |
| GET | `/me` | recruiting users | The recruiter view. `recruiter_id` is yours unless you are an owner or admin |
| GET | `/export.csv` | `view=agency`: owner, admin; `view=me`: as `/me` | One table as CSV (`table=` funnel, time_to_submit, submittals_by_recruiter, response_by_channel, response_by_template, jobs_without_submittal, work_done; for `view=me` my_jobs, queue_submittals, queue_replies, queue_matches, funnel, time_to_submit, response_by_channel, work_done). The page shows the first rows of a long list; the CSV has all of them |

## Weekly email

`analytics.weekly_digest` (Celery beat, Monday 13:00 UTC, the bench email's clock) mails each
owner the last full Monday-to-Sunday week, for agencies that have Recruitment on
(`lookup_recruitment_agencies()`, migration 0018). An agency with no activity that week, and a
person with none, are left out. Each owner gets a week once (an `analytics.weekly_digest_sent`
activity on the user, checked under an advisory lock). A temporary mail failure is recorded for
the owners who got it and raised, so the task retries and mails only the rest.

## Files

- `filters.py`: the range and the job conditions every query shares.
- `metrics.py`: funnel, time to submit, per recruiter, response rates, alerts, work done.
- `queue.py`: my jobs and my queue.
- `service.py`: the two views and the filter options.
- `exports.py`: CSV of every table. `digest.py`, `tasks.py`: the weekly email.
- `router.py`: HTTP only. `schemas.py`: response models.
