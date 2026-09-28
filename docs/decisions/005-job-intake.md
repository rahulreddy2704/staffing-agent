# 005: Job order intake: paste, form and email (C2)

**Status:** accepted (C2, 2026-09-28).

## Decisions

### Three intake paths, one parse

Pasted text and emails both become a draft `job_orders` row with `description_raw`, and are
parsed by the same Celery task. A job typed into the form isn't parsed. Its fields are the
recruiter's, so they're all locked (`edited_fields`) in case a description is added and read
later.

### Email intake through SendGrid Inbound Parse

- SendGrid already sends C0's email, so it's one vendor instead of two. The adapter
  (`integrations/inbound_email.py`) is the only code that knows SendGrid's form field names.
- **Addresses:** each agency has `jobs+<token>@INBOUND_EMAIL_DOMAIN`. The token is 32 random hex
  characters in `agencies.inbound_email_token`, not the agency's name or id. Guessing another
  agency's address is therefore not practical, and owners or admins can rotate it after a leak.
- **Finding the agency:** the tenant isn't known when mail arrives. A new SECURITY DEFINER
  function, `lookup_inbound_address(token) → agency_id`, finds it, following the pattern from
  [ADR 002](002-tenancy.md). Everything after that runs in a tenant session.
- **Authenticating the webhook:** Inbound Parse can't sign its requests, so the webhook URL
  carries `INBOUND_WEBHOOK_SECRET` (32+ characters in production, compared in constant time).
  Without it, the endpoint is off.
- **Who may send:** anyone may email the address; the owner chose this over "team members only".
  Recruiters forward client emails, and clients may email it directly. The safeguards:
  - only drafts are created, and a person must activate them;
  - `INBOUND_DAILY_LIMIT` messages per agency per day;
  - the sender, SPF and DKIM results are recorded;
  - an unknown address gets a quiet 200 (`ignored`), so SendGrid doesn't retry and the response
    reveals nothing.
- **Duplicates:** SendGrid retries deliveries it thinks failed. The Message-ID is unique per
  agency, so a retry never creates a second job.
- **The clock:** the email's own Date header sets `received_at`, capped at the time it arrived.

### Parsing and grounding

- The `job_parse` prompt asks for extraction only. The must-have / nice-to-have split is the
  model's call, guided by the job order's own wording ("required", "preferred", "a plus").
- As with resumes, grounding drops what the text doesn't contain:
  - titles, client names, skills, durations and work-authorization statements;
  - rates and years, as numbers (`$120,000` and `120k` both count);
  - C2C, when the text never mentions C2C, W2 or 1099.

  The grounding helpers moved to `app/ai/grounding.py` so both parsers share them.
- A skill in both lists stays a must-have: it's safer to over-require than to miss one.

### Clients

- A small `clients` module with a normalized, per-agency unique `name_key`.
- A parse links a job to an existing client by that key. It never creates a client on its own,
  because a misread company name shouldn't add rows. Instead the job offers
  `suggested_client_name`, and a recruiter adds it with one click.

### Locked rows are re-read

The job service's `SELECT … FOR UPDATE` also re-reads the row (`populate_existing`). A parse
task may have changed the job since the caller's session loaded it; a long-lived session in the
seed script hit exactly that.

## Deferred

| Item | Why it can wait | Where |
|---|---|---|
| Job embeddings | Only matching uses them, and matching chooses how | C3 |
| Starting matching when a job is activated | The hook is `activate_job()`; matching doesn't exist yet | C3 |
| A clients page (contacts, notes, jobs per client) | Clients are picked or added inline in job forms; C6 needs contacts for submittal emails | C6 / C12 |
| Duplicate job detection (the same req from two sources) | Message-IDs stop duplicate deliveries; spotting the same job pasted twice needs a review flow | Later |
| Per-agency sender allowlist, and replying to the sender | Drafts plus the daily cap limit abuse for now | C12 / C13 |
| Reopening filled or closed jobs | Not needed for pilots | Later |
| Measuring C2's Done-when items that need the model | `scripts/eval_job_parsing.py` is ready. It needs `ANTHROPIC_API_KEY`, which isn't set on the build machine yet | When the key is added |
