# 020: Follow-up nudges send through outreach and record every step (C9)

**Status:** accepted (C9, 2026-10-10).

## Decisions

### Rules are rows, created with defaults on first read

`nudge_rules` has one row per agency and trigger, created the first time anyone reads the
rules (the Settings tab, or the beat for an agency that never opened it).
- A table, not `agencies.settings`: rules have typed, constrained fields (delay, repeats,
  channel, a template), an `enabled` flag and an `active_since` date, and the engine joins
  on their ids. Settings JSON would need all of that re-validated by hand, and the
  per-agency JSON would grow with C10 and C11.
- Lazy creation covers agencies that exist before C9 without a data migration, and a later
  release that adds a trigger creates its row the same way. Creating logs `nudge_rule.created`.
  Two people reading at once create each rule once (a unique key and a savepoint).
- Six triggers, because the first rule has two anchors that need different templates:
  `outreach_no_reply`, `prescreen_pending`, `start_confirm`, `start_checkin`,
  `client_followup`, `ghosting_risk`. The first four send a message; the last two make a task.
- Owners and admins edit; every signed-in recruiter reads. Templates use outreach's
  `{{variables}}` and its renderer and validator (`rendering.template_problems` now takes the
  extra variables `start_date` and `screening_link`); `{{personal_note}}` isn't allowed.
- **A rule never reaches back.** `active_since` is set when a rule is created or switched on,
  and only messages sent, submittals sent and so on after it are counted. Without it, the
  first beat after deploy would nudge every unanswered message from the last month.
- Defaults are on: 24 h no reply (2 nudges, 24 h apart), 24 h pre-screen link not started
  (2 reminders), 48 h before the start date, 9 am on the start day, 48 h with no news on a
  client submittal (up to 3 reminders), and ghosting risk after 2 unanswered nudges and
  24 h.

### Candidate messages go through outreach, never around it

A nudge is an `OutreachMessage` of kind `outreach`, queued with `sending.queue()` after
`compliance.check()`, exactly as "contact top N" does.
- Consent, opt-outs (a suppressed number or an unsubscribed address), the daily and weekly
  limits and quiet hours apply, and delivery checks them again before the provider call.
  Nudges count toward the limits like any message we start.
- **Quiet hours:** a nudge due at night is queued as `scheduled`; outreach's dispatcher
  releases it when the window opens. The step says `held_for_quiet_hours`.
- A nudge that is blocked for good (opted out, no consent, no address, do not use) cancels
  the sequence; one blocked for now (a limit, a missing setting) is recorded as skipped.
- The channel is the rule's: `auto` (text if they agreed to texts, else email), `sms` or
  `email`. The message is sent under the name of the recruiter who sent the first message, from
  their mailbox for email, but logged as queued by the system (`sending.queue` takes an
  optional actor now).

### One ledger makes it idempotent and explains itself

`nudge_steps` is unique on (rule, subject, step). A subject is what the rule counts from: the
unanswered message, the pre-screen, the placement or the submission. The engine writes the
step and queues the message in one savepoint; the loser of a race hits the unique key and
rolls back both, so the beat can run twice, or on two workers, and a nudge goes out once.
- A step that is due but doesn't go out is recorded too (`skipped` or `cancelled`, with the
  reason), so the timeline says why nothing was sent. Steps that aren't due have no row.
- Editing a rule applies to steps not yet taken: delays are read from the rule each run.

### A reply stops the sequence in the same transaction

`outreach.inbound.store_reply` calls `nudges.actions.candidate_replied()` right after the reply
is stored (one import and one call there). It:
1. recalls a nudge still waiting to go out (`scheduled` or `queued`: marked `failed`,
   "Cancelled: the candidate replied", and its step `cancelled`);
2. adds a `cancelled` step to every open no-reply, pre-screen or confirm sequence of that
   candidate, which also stops repeats;
3. closes an open ghosting flag.
A nudge already handed to the provider can't be recalled. The engine checks for a reply
again before every step, so a missed hook can't send a nudge either. The start-day check-in
is a fresh question, so a reply to the confirmation doesn't cancel it.
Other stops, checked each run: the job isn't active or on hold (filled, closed, draft), the
match is rejected or applied, a live submission exists, the pre-screen was started or ended, the
placement isn't scheduled or active, or the submission isn't placed any more.

### Client follow-ups and ghosting flags are tasks, never messages

`follow_ups` holds them. A client reminder uses BS6's follow-up clock (`board.follow_up_due`
now takes the delay): a submittal still `applied` with no status change or follow-up for the
rule's hours. Nothing is sent to the client. "I followed up" calls the same
`board.mark_followed_up` as the board's button, so the next reminder counts from then; a
dismissed one comes back after the gap. A ghosting flag appears when an outreach or
pre-screen sequence got its threshold of nudges, none answered, and the last was a day ago;
it shows on the follow-up list, in the timeline and as a badge on the match. Each beat closes
tasks that no longer apply (the client answered, the job closed). Dismiss, snooze and done
are logged. Recruiters see their own and unassigned tasks; owners and admins can see all.

### Placements record when someone starts

The status change to `placed` (BS6's board and C6's client status, one code path
`submissions.service.change_status`) takes an optional `placement` (start date, end date,
rates). It is also editable at `PUT /submissions/{id}/placement`. Moving a submission off
`placed` or cancelling the placement stops the start-day messages. Start-day messages go out
at 9 am in the candidate's time zone (from their state), 2 days before and on the day.

### Timeline

Every step logs `nudge.fired`, `nudge.skipped` or `nudge.cancelled` on an `nudge_step`
entity, and tasks and placements log theirs. The candidate's and the job's timeline include
them (`nudges.timeline`, the same pattern as matches). The nudge is an outbound message in
the conversation, labelled "Automatic nudge" (`MessageOut.nudge`).

### Not done

- One beat run looks at up to 200 subjects per rule, oldest first. Subjects that aren't due
  (inside the repeat gap, or with an open reminder) are left out in SQL, so they don't crowd
  out the ones that are; the next run takes the rest.
- Overlapping runs rely on the unique key, not a lock.
- A reply that lands in the seconds between a step's reply check and its commit can't recall
  that nudge (the reply hook can't see an uncommitted step). It goes out once; the sequence
  still ends. Stopping is also best effort: if the hook fails, the reply is still stored (a
  STOP is acted on) and the engine's own reply check before each step is the backstop.
- Raising a rule's repeat count lets sequences that ended at the old count go on, and the
  start rules (which look at start dates near today) ignore `active_since`.
- Moving a placement's start date after the confirmation went out sends no second
  confirmation (one step per placement and number).
- A nudge held for quiet hours is called back each run if the job closed, the match was
  rejected, the pre-screen was started or the placement ended. A start message that can't go
  out for a limit or a missing setting waits, and is dropped when its window closes.
- "What the rules did" on the follow-ups page shows every recruiter's candidates, as the
  candidate list does.
- A start message is tied to the job like any outreach, so a reply is attributed to it. It
  doesn't move the match back to "contacted" (`record_contact` leaves `applied` alone), and an
  "interested" reply never starts a pre-screen for a candidate already submitted to the job
  (`prescreen.links.offer`), so "Yes, I'll be there" doesn't send a link.
- Quiet hours can hold a nudge past its repeat gap; the next step then follows the gap from
  when the previous one fired.

## Data model

All four tables are tenant tables: `agency_id`, row-level security, `UNIQUE (agency_id, id)`
and same-agency foreign keys.

- `nudge_rules`: `trigger` (6 values), `enabled`, `delay_hours` (0 to 720), `max_repeats`
  (1 to 5; for ghosting risk the unanswered nudges needed), `repeat_hours`, `channel`
  (`auto`, `sms`, `email`), `subject`, `body` (null for the two task rules), `active_since`,
  `updated_by_user_id`. Unique on (agency, trigger).
- `nudge_steps`: `rule_id`, `subject_id`, `step`, `candidate_id`, `job_id`, `status`
  (`fired`, `skipped`, `cancelled`), `reason`, `due_at`, `fired_at`, `message_id`. Unique on
  (agency, rule, subject, step).
- `follow_ups`: `kind` (`client_followup`, `ghosting_risk`), `status` (`open`, `done`,
  `dismissed`), `step_id` (unique), `candidate_id`, `job_id`, `submission_id`,
  `assigned_user_id`, `reason`, `due_at`, `snoozed_until`, `resolved_at`,
  `resolved_by_user_id`, `resolution`.
- `placements`: `submission_id` (unique), `start_date`, `end_date`, `bill_rate`, `pay_rate`,
  `rate_unit` (set when a rate is), `status` (`scheduled`, `active`, `ended`, `cancelled`).
- `lookup_nudge_agencies()`: a SECURITY DEFINER function returning the ids of agencies with
  Recruitment on, for the beat.

## Architecture

`apps/api/app/modules/nudges`: `models.py`, `defaults.py` (the six rules and their limits),
`rules.py` (create, edit, preview), `discovery.py` (SQL: what each rule is about),
`engine.py` (the beat body), `stops.py` (stop reasons, recalling held nudges), `actions.py` (reply hook, follow-up list and actions),
`placements.py`, `timeline.py`, `router.py`, `tasks.py`. Celery beat runs `nudges.evaluate`
every 5 minutes; it visits each agency with Recruitment on (`recruitment_enabled`) in its own
tenant session. Messages are queued through `outreach.sending.queue`, replies are hooked in
`outreach.inbound.store_reply`, and the status code is `submissions.service.change_status`.
Web: `/follow-ups` (list and sidebar count), Settings → Follow-ups (rules with a live
preview), a placement form when a submission is marked placed, and an "Automatic nudge" label
in the Inbox.
