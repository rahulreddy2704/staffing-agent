# outreach module (C4)

Reaching shortlisted candidates by text and email within minutes, with a personal first line,
and keeping each conversation in one place. Replies are classified so recruiters see who is
interested first.

## Flow

1. **Contact top N** from a job's Matches tab (`batches.contact_matches`).
   - A dry run plans each of the top N matches (new or shortlisted, best first, at most 50):
     the channel, the reason anyone is skipped, and when a held text will go out.
   - The recruiter then sends to all of them in one click.
   - Channel `auto` texts candidates who agreed to texts (`sms_opt_in`) and emails the rest.
2. **One candidate** from the Contact sheet (`sending.draft_for_match`, `send_to_match`). The
   recruiter can edit the draft, including the AI's line, before it goes.
3. Each message is **queued** (`sending.queue`), then a Celery task **sends** it
   (`delivery.send_message`).
   - The AI line is written first.
   - The task then checks consent, opt-outs, limits and quiet hours again (a STOP may have
     arrived), and checks opt-outs once more right before each provider call.
   - Only failures where the provider certainly didn't get the message (no connection, rate
     limited) are retried. A timeout or 5xx after sending may mean it went out, so the
     message is recorded as sent with a "Not confirmed" note: it counts toward limits and
     "already contacted", and is never sent twice. So does any unexpected error.
   - If two messages to the same candidate about the same job are queued at once (a double
     click, two recruiters), only the earlier one sends; the later one is blocked as
     "already contacted". Follow-ups after the first went out are allowed.
4. **Replies** arrive by webhook (`inbound.py`): Twilio for texts, SendGrid Inbound Parse for
   email. They are stored at once and threaded. A Celery task classifies them seconds later;
   if that task is lost, `outreach.dispatch_due` re-queues any reply still unlabelled after
   five minutes.
5. **Inbox** (`inbox.py`): every conversation, newest first, with views for needs reply,
   interested, unread and unknown senders. Recruiters reply from there and correct labels.

## Channels and senders

- **Text:** Twilio, from the agency's own number (Settings → Outreach).
  - The number must be on StaffPilot's Twilio account (checked when it's saved).
  - Incoming texts are routed by the number they were sent to. Every number an agency ever
    used stays in `agency_sms_numbers`, so a STOP to an old number still reaches it.
  - A number can never move to another agency.
- **Email:**
  - From the recruiter's own mailbox when they connected one (BS5, Settings → Mailbox).
  - Otherwise from `OUTREACH_EMAIL_FROM` under the recruiter's name.
  - Either way, Reply-To is `reply+<token>@INBOUND_EMAIL_DOMAIN`, so the answer comes back to
    the Inbox and is attributed to the exact message (ADR 014).
- `SMS_BACKEND=console` and `EMAIL_BACKEND=console` log messages instead of sending. In that
  mode the Inbox has a "simulate an incoming text" form for testing.

## Compliance (TCPA, CTIA, CAN-SPAM): `compliance.py`, `rendering.py`

- **Consent:**
  - Texts need the candidate's `sms_opt_in`, unless they texted us in the last 24 hours.
  - Texts only go to US numbers.
- **Opt-outs:**
  - STOP-style replies (the FCC's revocation words), a reply read as "stop contacting me"
    (including, without the AI, a short reply with "stop", "quit", "cancel" or "revoke"), an
    email unsubscribe and a carrier's "unsubscribed" error all add a **suppression**. It blocks
    that address on that channel for the whole agency, whatever candidate record it is on.
  - STOP is acted on in the same transaction that stores the text.
  - An email opt-out blocks the address we write to, and also the address it came from
    when that's another one.
  - START, or YES on a blocked number, lifts a text suppression and gives consent.
  - A recruiter correcting an AI or phrase-rule "opt out" lifts that block. It restores
    only the consent the block took away, never consent the candidate didn't give.
  - A STOP, unsubscribe or carrier opt-out that arrives later takes the block over, so a
    correction can't undo it.
  - HELP is left to Twilio's default keyword replies, which must stay on for the account.
- **Quiet hours:** texts go out between the agency's start and end hour in the candidate's
  time zone, from their state. An agency can narrow the default 8 am to 8 pm window but never
  widen it (the strictest state rule is 8 am to 8 pm). A state that spans zones, or an
  unknown one, must be inside the window in every zone it could be in. With no state, a
  Hawaii (808), Alaska (907), Puerto Rico and the US Virgin Islands (787, 939, 340), Guam (671),
  the Northern Marianas (670) or American Samoa (684) number uses that zone. Held texts wait as
  `scheduled`, and `outreach.dispatch_due` releases them every minute.
- **Limits:** at most 2 messages a day and 4 a week that we start per candidate (agency
  setting). Replies within 24 hours of the candidate's message are exempt.
- **What code adds:**
  - The first text in a conversation names the agency and ends "Reply STOP to opt out."
  - Every email ends with the agency's postal address and an unsubscribe link, and carries
    `List-Unsubscribe` plus one-click POST.
  - Templates can't remove any of this.
  - Email outreach is off until the postal address is set.

## AI

- **Personal note** (`personalize.py`, prompt `outreach_personalize`): one line about the
  candidate's matching experience, put in place of `{{personal_note}}`.
  - It reads matching's scrubbed profile: no name, contact, location, work authorization or
    protected attributes (rule 7).
  - It must cite evidence from the profile (rule 6). Every number, every named term
    (capitalized words, acronyms, C++ style names) and every known skill in the line must
    be in the profile.
  - It may not mention pay or promise anything.
  - Any failure sends the message without the note.
- **Reply labels** (`classify.py`, prompt `reply_classify`): `interested`, `not_interested`,
  `question`, `wrong_number`, `opt_out`, or `other` (low confidence).
  - Without the AI, simple phrase rules answer.
  - Keywords (STOP / START / HELP) are handled before either.
  - The label also sets the match's `response`.
  - `interested` sends the pre-screen link (C5, `prescreen` module), through `sending.queue`.

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/outreach/templates` | signed in | `channel?` → templates, including the built-in default (`id: null`) when none is set |
| POST | `/outreach/templates` | owner/admin | `{name, channel, subject?, body, is_default}` |
| PATCH | `/outreach/templates/{id}` | owner/admin | Any of the fields above |
| DELETE | `/outreach/templates/{id}` | owner/admin | Archives it |
| POST | `/outreach/templates/preview` | signed in | `{channel, subject?, body, job_id?}` → rendered text and problems |
| GET, PATCH | `/outreach/settings` | read: signed in; edit: owner/admin | Texting number, postal address, quiet hours, limits; readiness and how email is sent (`email_sender`, `email_from`) |
| POST | `/jobs/{id}/outreach` | signed in | Contact top N: `{channel: auto/sms/email, top_n, match_ids?, sms_template_id?, email_template_id?, personalize, dry_run}` → plan and counts |
| GET | `/jobs/{id}/outreach` | signed in | The job's Outreach tab: one row per contacted candidate |
| POST | `/matches/{id}/outreach/draft` | signed in | `{channel, template_id?, personalize}` → an editable draft |
| POST | `/matches/{id}/outreach` | signed in | Send one message (the edited draft or the template) |
| GET | `/inbox/threads` | signed in | `view` (all, needs_reply, interested, unread, unknown), `channel`, `limit`, `offset` |
| GET | `/inbox/threads/{id}` | signed in | The conversation, its jobs, opt-out state and why a reply is blocked |
| POST | `/inbox/threads/{id}/read` | signed in | Mark read |
| POST | `/inbox/threads/{id}/messages` | signed in | `{body, subject?}`: a reply |
| PATCH | `/outreach/messages/{id}` | signed in | `{label}`: correct a reply's label |
| GET | `/candidates/{id}/threads` | signed in | A candidate's conversations |
| POST | `/outreach/dev/inbound-sms` | signed in, console SMS only | Simulate an incoming text |
| POST | `/inbound/sms/{secret}`, `/inbound/sms-status/{secret}` | Twilio | Incoming texts and delivery updates (path secret + Twilio signature) |
| GET, POST | `/unsubscribe/{token}` | public | Unsubscribe page status; POST unsubscribes (also the one-click List-Unsubscribe POST) |

Email replies reach `POST /inbound/email/{secret}` (jobs module), which hands `reply+` and
`unsubscribe+` addresses to `inbound.receive_email`.

## Activities

- `outreach_batch.created`.
- `outreach_message.queued`, `.sending`, `.sent`, `.failed`, `.blocked`, `.scheduled`,
  `.released`, `.requeued`, `.received`, `.classified`, plus the delivery updates (`.delivered`,
  and others).
- `outreach_thread.read`, `contact.opted_out`, `contact.opted_in`.
- `message_template.created`, `.updated`, `.archived`, and
  `agency.outreach_settings_updated`.

## Settings

`SMS_BACKEND`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `INBOUND_SMS_SECRET`,
`PUBLIC_API_URL`, `OUTREACH_EMAIL_FROM` and `LLM_OUTREACH_MODEL` (all optional in
development). See `app/core/config.py`.

## Files

| File | What |
|---|---|
| `batches.py` | Contact top N |
| `sending.py` | Queueing |
| `delivery.py` | The send task |
| `inbound.py` | Webhooks |
| `inbox.py` | Reads |
| `service.py` | Templates, settings, preview |
| `compliance.py` | Who, when, which channel |
| `rendering.py` | Templates and compliance text |
| `personalize.py`, `classify.py` | The AI |
| `agency_settings.py` | Settings stored on the agency |
| `tasks.py` | Celery tasks |

## Measuring it

- `tests/modules/outreach/`:
  - 20 candidates contacted in one click;
  - STOP blocks every later text to that number;
  - replies threaded and classified;
  - quiet hours and limits;
  - sending from the recruiter's mailbox;
  - the phrase rules label at least 70% of the 64 labelled replies in
    `tests/fixtures/outreach/replies.jsonl`.
- `scripts/eval_reply_classification.py` (`make eval-replies`): the AI on the same 64 replies.
  It passes at 90% correct, no missed opt-out, and every call under 20 seconds. Needs
  `ANTHROPIC_API_KEY`.
