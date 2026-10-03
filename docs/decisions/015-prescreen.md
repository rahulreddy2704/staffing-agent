# 015: Pre-screen: rules decide, the AI reviews; the link rides outreach (C5)

**Status:** accepted (C5, 2026-10-03).

## Decisions

### Knockouts and the score come from rules, never from the model

A knockout ends a candidate's chance at a job, so it must be explainable and repeatable.
- The answers that can knock out (rate, work authorization, sponsorship) are read by rules:
  yes/no phrases, amounts per hour or per year.
- An answer the rules can't read gets one follow-up, then counts as "unclear": a red flag,
  never a knockout.
- The thresholds are agency settings (rate tolerance above the job's max, work authorization,
  sponsorship).
- The fit score, red flags and 5-line summary are computed from the structured answers by
  rules too, so every line in the summary traces to something the candidate said.

### The AI only reviews skill answers and words follow-ups

The AI writes the 3-5 skill questions from the job's must-haves, rates each skill answer
(0-3) and asks for detail when an answer is vague.
- It reads the job and the answer with the candidate's name and contact details scrubbed.
- A rating above "thin" must quote the answer; otherwise the rules' rating stands.
- Any text it writes is dropped for a template when it mentions pay, offers, promises or
  protected attributes.
- Without an API key, templates and rules run the whole screen.

### The link is an outreach message

The link goes out through outreach's send path, on the channel the candidate replied on, so
consent, suppressions, quiet hours and limits apply, and delivery checks them again.
- It usually counts as a reply (the candidate wrote in the last 24 hours).
- A blocked link cancels the screen; its token never works.

### One screen per candidate and job

A partial unique index allows one active screen per candidate and job. No new screen starts
while one is open or after one finished; an expired one can be replaced by a new
"interested" reply.

### The token is the only key

The chat is public. The token is 128 random bits, looked up through a SECURITY DEFINER
function. Answers are size-capped and rate-limited per screen, and the page sends no Referer.
The candidate never sees the score, flags or summary.

## Consequences

- Screens are consistent and auditable, but a rule may miss an unusual phrasing; it then
  asks once more and flags "unclear" for the recruiter.
- Voice pre-screens (planned later) can reuse the script, rules and results.
