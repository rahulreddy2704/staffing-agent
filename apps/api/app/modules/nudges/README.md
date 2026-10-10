# nudges module (C9)

Follow-ups from submit to start: nudges for candidates who go quiet, start-date messages,
reminders for the recruiter to chase a client, and a flag for candidates who may be ghosting.
Recruitment only. Why it is built this way: `docs/decisions/020-follow-up-nudges.md`.

## The rules (Settings → Follow-ups)

One row per agency and trigger, created with these defaults on first read. Owners and admins
edit; everyone else reads.

| Trigger | Default | What it does |
|---|---|---|
| `outreach_no_reply` | 24 h after the message, up to 2 times, 24 h apart | Texts or emails a candidate who hasn't answered the outreach |
| `prescreen_pending` | 24 h after the link, up to 2 times | Sends the pre-screen link again if it wasn't started |
| `start_confirm` | 48 h before the start day (9 am local) | Asks a placed candidate to confirm |
| `start_checkin` | 9 am local on the start day | Checks in on the first day |
| `client_followup` | 48 h with no status change, up to 3 times | A task: follow up with the client (nothing is sent to them) |
| `ghosting_risk` | 2 unanswered nudges, 24 h after the last | A flag on the candidate and the match |

Each message rule has a delay, a repeat count and gap, a channel (`auto`, `sms`, `email`), a
subject and a body. Variables: `first_name`, `job_title`, `rate`, `location`, `recruiter_name`,
`agency_name`, plus `start_date` (start rules) and `screening_link` (pre-screen). The preview
fills them with sample values or a real job's.

## How it runs

`nudges.evaluate` (Celery beat, every 5 minutes) calls `engine.evaluate()`: for each agency
with Recruitment on, each enabled rule finds its due subjects (`discovery.py`) and does the
next step.
- **Messages** go through `outreach.sending.queue()` after `compliance.check()`: consent,
  opt-outs, limits and quiet hours apply (a night-time nudge is `scheduled` and released by
  `outreach.dispatch_due`).
- **Steps are idempotent**: `nudge_steps` is unique on (rule, subject, step).
- **A step that can't go out** is recorded as `skipped` (a limit, a missing setting) or
  `cancelled` (opted out, replied, job closed, ...) with its reason.
- **A rule never reaches back**: only things after `active_since` count.

A sequence stops when the candidate replies (`actions.candidate_replied`, called from
`outreach.inbound.store_reply`, which also recalls a nudge held for quiet hours and closes a
ghosting flag), the job closes or fills, the match is rejected or the candidate was
submitted, the pre-screen was started, the placement is cancelled or the submission leaves
`placed`, or the candidate opts out.

## Placements

`placements` (one per submission): start date, end date, bill and pay rate, status. Recorded
with the status change to `placed` (`POST /submissions/{id}/status` and
`POST /submittals/{id}/status` take a `placement` object) or later with `PUT
/submissions/{id}/placement`. The start rules count from `start_date`.

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/nudges/rules` | signed in | The six rules, created on first read; with each rule's limits and variables |
| PATCH | `/nudges/rules/{id}` | owner/admin | `{enabled?, delay_hours?, max_repeats?, repeat_hours?, channel?, subject?, body?}` |
| POST | `/nudges/rules/preview` | signed in | `{trigger, channel?, subject?, body?, job_id?}` → the text and email as rendered, and problems |
| GET | `/follow-ups` | signed in | `scope` (`mine`, or `all` for owners/admins) → `{tasks, fired_today, count}` |
| GET | `/follow-ups/count` | signed in | `{count}` open and not snoozed (the sidebar badge) |
| POST | `/follow-ups/{id}/dismiss`, `/snooze`, `/done` | the task's recruiter or an admin | `snooze` takes `{hours}`; `done` takes `{note?}` and, for a client reminder, restarts BS6's follow-up clock |
| GET, PUT | `/submissions/{id}/placement` | same scope as the submission | Read or set `{start_date, end_date?, bill_rate?, pay_rate?, rate_unit?, status?}` |

All except the placement routes need Recruitment (`recruitment_only`); the placement routes
use `in_submission_scope`, as the other submission routes do.

## Activities

`nudge.fired`, `nudge.skipped`, `nudge.cancelled` (entity `nudge_step`), `follow_up.created`,
`.done`, `.dismissed`, `.snoozed` (entity `follow_up`), `nudge_rule.created`, `.updated`,
`placement.recorded`, `.updated`. A candidate's and a job's activity timeline include them.

## Files

| File | What |
|---|---|
| `models.py` | `NudgeRule`, `NudgeStep`, `FollowUp`, `Placement` |
| `defaults.py` | The six default rules, their limits, template variables and validation |
| `rules.py` | Create on first read, edit, preview |
| `discovery.py` | SQL: the subjects each rule is about |
| `engine.py` | The beat body |
| `stops.py` | Why a sequence stops; calling back nudges held for quiet hours |
| `actions.py` | The reply hook; the follow-up list, dismiss, snooze, done |
| `placements.py` | Record and edit a placement |
| `timeline.py` | Timeline entities, the nudge label on messages, ghosting flags on matches |
| `tasks.py` | `nudges.evaluate` |

## Measuring it

`tests/modules/nudges/`: a controllable clock (`conftest.py`) moves outreach, pre-screen and
nudge time together. Each default rule firing on schedule and not before; spacing and the
repeat limit; running the beat twice (and losing a race) sending once; a reply stopping the
sequence, also while a nudge is held for quiet hours; quiet-hours hold and release; opt-outs;
limits; closed job; the rules API and its validation; tasks (dismiss, snooze, done);
placements; Recruitment gating, bench sales and tenant isolation.
