# 013: The tracker: milestones over current status, a restartable reminder, no bench cost (BS6)

**Status:** accepted (BS6, 2026-10-03).

## Decisions

### Count stages by when they were first reached

A submission's status is where it is now; managers ask how many reached an interview. A
submission that was interviewed and then rejected must still count as an interview, so BS5's
`set_status()` stamps `vendor_responded_at`, `interviewed_at` and `placed_at` the first time each
stage is reached. The tracker allows corrections: a move back along applied → vendor replied →
interview → placed means the later stages didn't happen, so it clears them. A rejection keeps
what was reached.

### The 48-hour reminder restarts on any news

"No vendor reply in 48 hours" is a submission still "applied" whose latest status change or
follow-up is over 48 hours old. Recording a follow-up restarts the clock; so does a correction
back to "applied". Following up is offered only while it's "applied", the only state the
reminder covers.

### Aggregates on request, scoped by row-level security

The dashboard is a dozen aggregate queries per request (0.11 s on 200 consultants and 3,000
submissions), so there's no cache or rollup table to keep in step. Each runs in the agency's
session. The weekly email lists agencies through a SECURITY DEFINER lookup, then reads each one
in its own session.

### Vendor reply rates

"Replied" is any vendor move after the submission went out (acknowledged, interview, rejected,
placed). BS2's stored `vendors.response_rate` is refreshed on every send and move, under a lock
on the vendor row; the dashboard's vendor table recomputes for the chosen period.

### No bench cost

The plan listed an estimated bench cost. There is no salary or cost data, and the user chose
to leave every bench-cost feature out (2026-09-30).

## Defaults chosen without a review

- Periods: the last 7, 14 or 30 UTC days, today included.
- The weekly email goes to the agency's owners, Mondays at 13:00 UTC (9 am US Eastern).
- "No submissions in 3 days" skips consultants on the bench for fewer than 3 days.
