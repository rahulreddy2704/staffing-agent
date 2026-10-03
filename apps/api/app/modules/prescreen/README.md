# prescreen module (C5)

Qualifying interested candidates automatically, 24/7: a short chat at a public link, with a
score, red flags and a 5-line summary for the recruiter.

## Flow

1. A reply is labelled `interested` (outreach's AI, phrase rules, or a recruiter's
   correction). `outreach/inbound.apply_label` calls `links.offer`, which records a screen
   (unless one is open or already finished for that candidate and job) and queues
   `prescreen.send_link`.
2. `links.send_link` builds the script (`script.py`), opens the chat (greeting and first
   question) and queues the link through outreach (`sending.queue`) on the channel the
   candidate replied on. Consent, opt-outs, limits and quiet hours apply, and delivery checks
   them again. A blocked link, or a task that fails, cancels the screen, so the next
   `interested` reply starts a new one.
3. The candidate answers at `/s/<token>` (`chat.py`): one question at a time, quick replies for
   yes/no, at most one follow-up per question. Each answer is handled under the screen's row
   lock (NOWAIT): a second answer sent meanwhile gets a 409 before any AI call.
4. A knockout closes the chat politely as soon as it is settled. Otherwise the last answer
   closes it. Either way the score, red flags and summary are computed then (`results.py`).
5. The job's Matches tab shows the result on the candidate's card, with the transcript.

## The script (`script.py`)

1. Still interested? (Yes/No; "No" closes it as `declined`.)
2. How soon could you start?
3. Hourly rate (or annual salary for a salaried job).
4. Authorized to work in the US? Need sponsorship?
5. Can you work at the job's location, or relocate? (Only for on-site and hybrid jobs with a
   location.)
6. 3-5 skill questions from the must-haves (nice-to-haves only to reach three).
7. The agency's own questions (Settings → Pre-screen), not scored.
8. Right to represent.

## Rules and AI

- **Rules** (`answers.py`) read yes/no, rates and start dates. An unreadable answer gets one
  follow-up (whose reply is read on its own first), then counts as unclear (a red flag).
  - A rate is the amount next to a pay unit ("65 an hour", "50-60k", "8,000 a month"), or
    the only number that isn't a duration; anything else is unclear.
  - Work authorization and sponsorship count only when clear: their specific words, or a
    short plain yes/no that doesn't contradict them. A wrong knockout is worse than none.
- **Knockouts** (`results.knockouts`) are rules on those answers: a rate more than the
  agency's tolerance above the job's max, no US work authorization, and (if switched on)
  needing sponsorship. Never the model.
- **AI** (`prescreen_questions`, `prescreen_answer`, `LLM_OUTREACH_MODEL`):
  - writes the skill questions;
  - rates skill answers 0-3 and asks a follow-up when one is vague.
  It reads the job and the answer with the name and contact details scrubbed
  (`matching.profile.scrub`). A rating above "thin" must quote the answer. Any wording about
  pay, offers, promises or protected attributes is replaced by a template. Without the AI,
  templates and rules do all of it.
- **Score** (0-100): interest 10, start date 10, rate 20, work authorization and sponsorship
  15, location 10, skills 35 (the average rating).

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/screens/{token}` | public | The chat: transcript, quick replies, progress, status |
| POST | `/screens/{token}/answers` | public | `{text}` (1-1,000 characters) → the chat; 409 when closed or expired, 429 past 20 a minute or 60 a screen |
| GET | `/jobs/{id}/prescreens` | signed in | The job's screens, newest first: status, score, summary, red flags, knockouts |
| GET | `/prescreens/{id}` | signed in | One screen with its answers and full transcript |
| GET, PATCH | `/prescreen/settings` | read: signed in; edit: owner/admin | `auto_send`, `questions`, `rate_tolerance_pct`, `knockout_no_work_auth`, `knockout_sponsorship`, `link_days` |

## Activities

`prescreen.created`, `.link_queued`, `.link_blocked`, `.link_failed`, `.answered`, `.completed`,
`.knocked_out`, `.declined`, `.expired`, and `agency.prescreen_settings_updated`.

## Files

| File | What |
|---|---|
| `links.py` | The C4 hook and the link task |
| `script.py` | The questions |
| `chat.py` | The public chat |
| `answers.py` | Reading answers (rules, and the AI for skills) |
| `results.py` | Knockouts, score, red flags, summary |
| `service.py` | The recruiter's reads and settings |
| `agency_settings.py` | Settings stored on the agency |

## Measuring it

`tests/modules/prescreen/`:
- knockout rules on test cases (`test_rules.py`);
- an interested reply gets the link and the finished screen reaches the job; knockouts by
  chat; one screen per candidate and job; opted-out candidates get no link; expiry, size
  caps and rate limits; the AI path with a fake model (`test_flow.py`).

`apps/web/tests/e2e/prescreen.spec.ts`: the candidate finishes on a 390 px phone in under
5 minutes, and the score and summary appear on the job.
