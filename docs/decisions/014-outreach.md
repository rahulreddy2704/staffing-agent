# 014: Outreach: one thread per address, checks at send time, replies routed by token (C4)

**Status:** accepted (C4, 2026-10-03).

## Decisions

### A conversation is an address, not a candidate or a job

A thread is one phone number or email address on one channel, the way the candidate sees it on
their phone or in their inbox.
- Each message records the job it was about.
- A text reply belongs to the job of the latest message we sent in the last 30 days.
- An email reply belongs to the exact message it answers, through its `reply+<token>@` address.
- Duplicate candidate records with the same number share one thread instead of splitting the
  conversation.

### Consent and opt-outs are checked twice, and suppressions outlive candidate records

Every message is checked when it is queued, and again inside the send task right before the
provider call. A STOP that arrives between "Contact top N" and the send still wins.

Opt-outs are stored as suppressions on the address and channel for the whole agency, not as a
flag on one candidate. So a re-import, a merge or a duplicate record can't bring a number back.
Only the candidate lifts one: START (or YES while blocked), an email re-subscribe, or a
recruiter correcting an AI "opt out" reading.

### Opt-out precedence and corrections

A STOP, unsubscribe or carrier opt-out is the candidate's own act. An opt-out read from a
reply's words (the AI or phrase rules) can be wrong, so a recruiter may correct it.
- When a firmer opt-out arrives while a correctable one is active, it takes the row over,
  so correcting the earlier reading can't unblock the number.
- A correction restores only the consent that block cleared (`cleared_candidate_ids`),
  never consent the candidate didn't give.
- The opt-out is checked once more right before every provider call, so a STOP that
  arrives while a send is in progress still stops it.

### Each texting number belongs to one agency, forever

Incoming texts are routed by the number they were sent to, and there's one platform Twilio
account.
- A number is accepted only when Twilio says the account owns it.
- Every number an agency used is kept in `agency_sms_numbers`, globally unique, so a STOP
  to an old number still reaches that agency.
- No other agency can claim the number later and receive the first agency's candidates.
- Moving a number between agencies is a support task, not a settings change.

### Quiet hours in the candidate's zone, conservatively

There's no per-candidate time zone, so the zone comes from the candidate's state. A state that
spans zones, or an unknown one, must be inside the agency's window in every zone it could be
in. The default window is 8 am to 8 pm, the strictest state rule. A text outside the window is
held (`scheduled`) and released by a beat task every minute. Replies within 24 hours of the
candidate's own message are exempt from quiet hours and limits: they started the conversation.

### A message that may have gone out is never resent

Only failures where the provider certainly didn't take the message are retried: no
connection, or rate limited. A timeout after sending, a 5xx, or a connection dropped after
the SMTP DATA step may mean it went out. Those are recorded as sent with a "Not confirmed"
note, so the limits and the "already contacted" check count them and nobody gets a second
copy. The adapters mark them with "uncertain" error
subclasses, so invites and BS5's vendor emails keep their retries.

The send task claims a message (`sending`) in one transaction and calls the provider outside
it. A worker that dies after the claim leaves the message in `sending`. The dispatcher marks it
failed rather than retrying, because a duplicate text is worse than a missed one. Messages
still `queued` with no task (a lost enqueue) are re-queued.

### Email from the recruiter's mailbox when there is one, replies always to the Inbox

The plan reuses BS5's mailbox for outreach email.
- When the recruiter connected a mailbox, outreach email goes from it over SMTP. Candidates see
  a real person, and the mail has the recruiter's domain reputation.
- Otherwise it goes from `OUTREACH_EMAIL_FROM` under the recruiter's name.
- In both cases Reply-To is the message's `reply+<token>@INBOUND_EMAIL_DOMAIN`. The answer
  reaches the Inbox through the existing SendGrid Inbound Parse webhook, and is attributed and
  classified like a text.
- BS5's mailbox is send-only (no IMAP), so a reply that ignores Reply-To and goes to the
  recruiter's own address is not seen. That's the accepted cost of not reading recruiters'
  inboxes.
- A mailbox whose password can't be decrypted falls back to the outreach address. That keeps
  outreach going, and the mailbox page already shows the error.

### The AI writes one grounded line, never the message

Templates are the agency's words. The AI adds at most one line (`{{personal_note}}`), from
matching's scrubbed profile, and the line is checked in code:
- every cited phrase and every number must be in the profile;
- it doesn't claim must-haves the resume lacks;
- it doesn't mention pay or promise anything.

Any failure drops the line, not the message. Compliance text (agency name, STOP line, postal
address, unsubscribe) is added by code after rendering, so neither a template nor the AI can
leave it out.

## Deferred

- **"Interested" → send the pre-screen link (C5).** C5 doesn't exist yet. An interested
  reply sets the thread to needs reply and the match's `response`. C5 adds the automatic link
  at that point (`inbound.apply_label`).
- **CTIA HELP replies** come from Twilio's default keyword handling, which must stay on
  (the app labels HELP as a question in the Inbox).
- **Duplicate emails without a Message-ID** aren't detected. Texts always have a sid, and
  inbound provider ids are unique per agency.
- **SMS segments and MMS.** Texts are plain. Templates are capped at 480 characters
  (3 segments), and incoming media is ignored.
- **Live Twilio and SendGrid checks** wait on the agency's Twilio number and account (see the
  Build Status document).
