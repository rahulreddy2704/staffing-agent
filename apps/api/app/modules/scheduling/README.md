# scheduling module (C8)

Interview scheduling: slots offered on a link, the interview put on the recruiter's calendar
(Google, Microsoft, or .ics email), reminders sent. Candidate messages go through outreach.

## Endpoints (under `/api/v1`; recruiter routes need Recruitment on)

| Method | Path | What |
|---|---|---|
| GET / POST / DELETE | `/calendar`, `/calendar/connect`, `/calendar/connection` | Status; start OAuth (`google`, `microsoft`); disconnect (204) |
| GET | `/calendar/callback/{provider}` | OAuth return, redirects to `/settings/calendar` |
| GET / PATCH | `/scheduling/settings` | Agency scheduling settings |
| POST | `/interview-offers` | Create an offer with slots (201) |
| POST | `/interview-offers/parse-slots` | Parse pasted slot text |
| GET | `/interview-offers`, `/interview-offers/{offer_id}` | List, one |
| POST | `/interview-offers/{offer_id}/resend`, `/cancel` | Re-send link; cancel offer |
| GET | `/interviews`, `/interviews/needs-scheduling`, `/interviews/stats`, `/interviews/{interview_id}` | List, unbooked, counts, one |
| POST | `/interviews/{interview_id}/reschedule`, `/cancel`, `/outcome` | Move, cancel, record outcome |
| GET | `/schedule/{token}` | Public: candidate's pick-a-time page |
| POST | `/schedule/{token}/book`, `/reschedule`, `/cancel`, `/other-times` | Public: book, move or cancel (until `candidate_cutoff_hours` before start), ask for other times |
| GET | `/schedule/{token}/calendar.ics` | Public: .ics of the booked interview |

The six public routes are in `tests/test_app.py` `PUBLIC_ENDPOINTS`.

Tables: `calendar_connections`, `interview_offers`, `interview_slots`, `interviews`, `interview_notices`.

## Celery and beat

- `scheduling.dispatch`, beat every 60 s (`workers/schedules.py`): `calendar_sync.dispatch()` looks up due
  interviews (`lookup_interview_due`) and processes each in its own tenant session.
- `scheduling.process_interview` and `scheduling.alert_other_times` are enqueued by `calendar_sync`; both skip Recruitment-off agencies.

## Settings and env

- `agencies.settings["scheduling"]` (`agency_settings.py`): `default_timezone` (America/New_York),
  `reminder_24h`, `reminder_1h`, `remind_client` (all true), `link_days` (1 to 30, default 7),
  `candidate_cutoff_hours` (0 to 168, default 24), `no_show_flag_count` (1 to 10, default 2).
- Env: `WEB_APP_URL`, `PUBLIC_API_URL`, `OUTREACH_EMAIL_FROM`, `GOOGLE_CALENDAR_CLIENT_ID` and `_SECRET`,
  `MICROSOFT_CALENDAR_CLIENT_ID` and `_SECRET`, `MICROSOFT_CALENDAR_TENANT` (default `common`).

## Activities

- `agency.scheduling_settings_updated`; `calendar_connection.created`, `.updated`, `.deleted`, `.failed`
- `interview_offer.booked`, `.rescheduled`, `.candidate_cancelled`, `.other_times_requested`, `.cancelled`,
  `.replaced`, `.link_queued`, `.link_blocked`, `.alert_sent`, `.alert_failed`
- `interview.booked`, `.outcome_recorded`, `.calendar_synced`, `.calendar_failed`, `.calendar_skipped`,
  `.notice_queued`, `.notice_sent`, `.notice_not_sent`, `.notice_failed`

## Rules it keeps

- Candidate messages use `outreach.compliance.check()` and `sending.queue()`; the candidate is never a calendar attendee.
- Public links use `lookup_interview_link` (SECURITY DEFINER), then `tenant_session`.

## Open gaps (confirmed in code)

- Rule 4 (CLAUDE.md) is not met: `oauth.py`, `connections.py`, `providers/google.py`,
  `providers/microsoft.py` and `providers/rest.py` call Google and Microsoft with `httpx` directly.
- `lifecycle.py` logs only `interview.booked` and `interview.outcome_recorded`; reschedule and cancel
  of an interview are not logged there.
