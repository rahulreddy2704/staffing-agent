# 006: Matching: filters, hybrid retrieval, rules score and AI rerank (C3)

**Status:** accepted (C3, 2026-09-28).

## Decisions

### Three stages, and a rules score under the AI

The plan's stages are hard filters, vector search (top 100) and an LLM rerank (top 30). We
added a deterministic rules score between retrieval and the rerank. It has three jobs:
- it picks which 30 candidates the AI sees;
- it's the final score when the AI is off or failing;
- it builds the must-have coverage chips, so every ✓ can be checked.

The weights are fixed in code (`scoring.py`: must-haves 50, nice-to-haves 10, experience 15,
relevance 20, location 5), and rejection reasons are stored for tuning them later. A candidate
with no must-have and no real title match isn't ranked at all. Otherwise a keyword hit on a
generic word like "engineer" put electrical engineers on a Java job.

**Why:** the build machine has no `ANTHROPIC_API_KEY` or `VOYAGE_API_KEY` yet, and an agency's
matching shouldn't stop when a vendor is down. Each run records its ranker (`ai` or `rules`)
and a warning when it fell back.

### Hard filters keep unknowns

Filters run in SQL (`filters.py`) and count what each removed. A candidate whose work
authorization, location or rate isn't on file passes with a flag ("Confirm work authorization").
Resumes rarely state visa status, and dropping every unknown would hide most of an agency's
database. Rates are compared in the job's unit at 2,080 hours a year, with 10% leeway on the pay
ceiling. The bill rate has no leeway, because the agency can't pay more than it bills.

"Not opted out" means reachable: a candidate who opted out of email and never agreed to SMS is
excluded, because outreach (C4) couldn't contact them.

### Hybrid retrieval, exact vector scan

- Vector search (pgvector cosine distance) is merged with Postgres full-text and skill-array
  search. The keyword side finds candidates without embeddings, which is every candidate until
  `VOYAGE_API_KEY` is set, and skills written differently. `skills.py` holds a short alias table
  ("RN license" = "Registered Nurse", "K8s" = "Kubernetes").
- The vector search is an exact scan, with no HNSW index. With the filters in the same query, an
  approximate index can return fewer than 100 rows (pgvector 0.6 has no iterative scans). At agency
  scale (tens of thousands of candidates) an exact scan is fast enough.
- The job's embedding is stored (`job_embeddings`) and reused until the job's text or the model
  changes.

### The AI rerank

- The top 30 go to Claude (`match_rerank@v1`) in six parallel batches of five, so a run stays
  near its 10-second budget. `LLM_RERANK_MODEL` can name a faster model than `LLM_MODEL`.
- Every key must come back exactly once, or the batch counts as failed.
- A strength that credits a must-have the resume doesn't show is dropped (rule 6).
- If any batch fails, the whole run uses rules scores, so one list never mixes two scales.

### Fairness (rule 7)

- The rules score's input type has no field for a name, contact details, age or photo.
- The AI sees a profile built for it (`profile.py`), labelled `c01`, `c02` and so on. It holds
  titles, total years, skills, roles with durations (not dates), degrees without schools, and
  certifications.
  - Free text is scrubbed of the candidate's name, emails, phones, links, honorifics, gendered
    pronouns, family-status words and stated ages.
  - Location, work authorization and rates never reach the model; the filters handle them.
- The prompt forbids considering protected attributes.
- Tests assert that none of these values appear in what's sent.

### Re-runs keep decisions

- A match is unique per job and candidate. A re-run updates the score, rank, reasons and
  coverage, but never the status, rejection reason or contact.
- Undecided matches that drop out of the results are deleted. Decided ones stay with `rank`
  null ("Not in the latest run").
- Each run stores a fingerprint of the job fields it read. When the requirements change after a
  run, the Matches tab offers a re-run.

### "Contact now" before outreach exists

C4 sends SMS and email. Until then, "Contact now" shows the candidate's phone and email
(respecting opt-outs) and records how they were reached. That sets the match to `contacted` and
updates the candidate's `last_contacted_at`. An email contact isn't recorded for someone who
opted out of email, and a text isn't recorded without SMS consent.

### Activity metadata holds no candidate names

Match activities are on the `match` entity, with the job id and title and the candidate id. They
show on the candidate's timeline; run activities show on the job's. The log is append-only, so a
name written there couldn't be removed later.

## Deferred

| Item | Why it can wait | Where |
|---|---|---|
| Learning from rejection reasons | They're stored; tuning needs real rejections | Later |
| Re-matching when candidates are added or edited | A recruiter can re-run; bulk re-matching fits reactivation | C12 |
| Geographic distance (commute radius) | Needs geocoding; the same-state filter is a stand-in | Later |
| An HNSW index for large agencies | Exact scans are fast at current scale | When an agency passes about 100k candidates |
| Sending from "Contact now" | That's outreach | C4 |
| A candidate's matched jobs on their page | Their timeline shows each decision | Later |
| Measuring AI ranking and speed | `scripts/eval_matching.py` is ready; it needs `ANTHROPIC_API_KEY` and `VOYAGE_API_KEY` | When the keys are added |
| A recruiter's picks for the evaluation set | The fixture's picks are a stand-in written with the fixture | Before relying on the score |
