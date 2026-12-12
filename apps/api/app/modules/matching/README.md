# matching module

The best candidates for a job, with reasons, in seconds. Matching runs automatically when a job is activated or made active again, and on demand. A recruiter then shortlists, rejects (with a reason) or contacts each match.

## Endpoints (under `/api/v1`)

| Method | Path | Who | What |
|---|---|---|---|
| GET | `/jobs/{id}/matches` | signed in | `status` (repeatable), `limit`, `offset` → `{run, stale, counts, items, total}`. Ranked first, then by score. `run` is the latest run (it may still be `queued`); `stale` means the job's requirements changed after the results were made |
| POST | `/jobs/{id}/matches/run` | signed in | Re-run matching → 202 with the queued run. 409 for a draft, filled or closed job, or while a run is queued (a run stuck for 15 minutes is replaced) |
| PATCH | `/matches/{id}` | signed in | `{status: new \| shortlisted \| rejected, rejection_reason?, rejection_note?}`. Rejecting needs a reason; `other` needs a note |
| POST | `/matches/{id}/contacted` | signed in | `{channel: phone \| email \| sms \| other}`: records a contact made outside StaffPilot (outreach, C4, sends the message). Sets the match to `contacted` and the candidate's `last_contacted_at`. Refused for email when the candidate opted out, and for SMS without consent |

## The run (`pipeline.py`, a Celery task)

1. **Hard filters** (`filters.py`), in SQL:
   - the candidate must be active;
   - reachable (not opted out of email with no SMS consent);
   - an allowed work authorization when the job restricts it;
   - in the job's state for onsite and hybrid jobs;
   - asking no more than the pay ceiling plus 10%, compared in the job's unit (2,080 hours a year). Without a pay ceiling the bill rate is the limit, with no leeway.

   Unknown values pass, and the match is flagged (`work_authorization_unknown`, `location_unknown`, `rate_above_max`). The run records how many candidates each filter removed.
2. **Retrieval** (`retrieval.py`):
   - Vector search: the job's embedding (stored in `job_embeddings`, reused while the job is unchanged) against candidate embeddings, top 100, exact scan.
   - Merged with keyword search: the job's skills (with their aliases) and its specific title words against candidate skills, profiles and resume text, top 150.
   - Without `VOYAGE_API_KEY`, or if Voyage fails, only the keyword search runs, and the run says so.
3. **The rules score** (`scoring.py`):
   - Weights: must-have coverage 50, nice-to-haves 10, experience 15, title relevance and vector similarity 20, location 5.
   - Skill evidence (`skills.py`) comes from the skill list, titles, summary and resume text. Spellings are normalized ("RN license" = "Registered Nurse", "3-way matching" = "Three-Way Matching").
   - A candidate with no must-have and no real title match isn't ranked.
4. **The AI rerank** (`rerank.py`, prompt `match_rerank`):
   - The top 30 by rules go to Claude in parallel batches of 5. Each comes back with a 0–100 score, a one-line summary, strengths and gaps.
   - A strength that credits a must-have the resume doesn't show is dropped.
   - If the AI is off (`ANTHROPIC_API_KEY`) or any batch fails, the whole run uses the rules score, with a warning. One list never mixes two scales.
   - `LLM_RERANK_MODEL` can name a faster model for this step.
5. **Saving:** the best 30 are stored; the UI shows 20, then the rest.
   - A re-run updates scores and ranks but keeps every decision.
   - Undecided matches that drop out are deleted. Decided ones stay with `rank` null.

## Fairness (rule 7)

- The scoring inputs (`CandidateFacts`) have no name, contact details, age or photo.
- The AI sees `profile.py`'s profile under an opaque key (`c01`): title, total years, skills, the summary, roles with durations, degrees and certifications.
- Free text is scrubbed of the candidate's name, emails, phones, links, honorifics, gendered pronouns, family status and stated age.
- Location, work authorization, schools, dates and rates are never sent; the filters handle them.
- The prompt forbids considering protected attributes.
- Tests check that none of these reach the AI.

## Activities

- `match_run.requested` (`trigger`, `job_id`), `match_run.completed` (`ranker`, `ranked`, `eligible`, `ms`), `match_run.failed`: shown on the job's timeline.
- `match.shortlisted`, `match.rejected` (`reason`), `match.reset`, `match.contacted` (`channel`): shown on the candidate's timeline. Metadata holds the job id and title and the candidate id, never the candidate's name.

## Measuring it

- **`tests/modules/matching/test_fixture_matching.py`**: the evaluation set in `tests/fixtures/matching` (10 jobs, 220 candidates, a reviewer's top 5 per job), ranked by rules with fake vectors. At least 70% of the picks must be in the top 10.
- **`scripts/eval_matching.py`** (`make eval-matching`): the same set with real embeddings and AI ranking when the keys are set. It also checks every run finishes in under 10 seconds.
- The picks were written with the fixture, as a stand-in for a recruiter's review; see its README.

Decisions and deferrals: [ADR 006](../../../../../docs/decisions/006-matching.md).
