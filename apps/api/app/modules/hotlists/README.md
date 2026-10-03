# hotlists module (BS3)

Each bench consultant's best open job orders, ranked every morning and whenever new jobs come
in, plus the recruiter's decisions about them. The other direction, a requirement's best bench
consultants, is C3's match run with the bench pool (`matching/bench.py`).

## How a list is made

1. **Who.** Marketable consultants: on the bench, bench status on bench or marketing, candidate
   status active (`matching.bench.marketable_condition`).
2. **Which jobs.** Active job orders not past `expires_at` (on-hold ones are left out: a hotlist
   is what to act on now). Both requirements and client job orders.
3. **Hard filters** (`matching/fit.py`, shared with requirement matching and BS4's checklist):
   visa and tax terms (rule 17), rate (the consultant's minimum within the pay ceiling + 10%),
   location (remote only, same state, a preferred location or open to relocating), still open.
   Unknown values pass with a flag to confirm. Also left out: jobs a recruiter turned down for
   this consultant (`decided`), and any job whose end client or role the consultant was already
   sent to through any vendor (`submitted`, rule 18).
4. **Score.** C3's rules score, with vector similarity rescaled across the consultant's jobs.
5. **AI.** The top 20 go to Claude (`hotlist_rerank` prompt) in parallel batches; assessments
   are reused while the prompt, profile and job are unchanged. Without a key, or if a batch
   fails, the list is ranked by rules with a warning.
6. **List.** The top 15. Undecided items that drop off are deleted; decided ones stay unranked.

## When it runs

- `hotlists.daily` (Celery beat, 11:00 UTC) for every agency with someone being marketed
  (`lookup_bench_agencies()`).
- Two minutes after any job's match run (`service.on_job_matched`, debounced per agency), so a
  source run that brings in many requirements refreshes once. A new requirement's match run is
  queued when its posting has been read (`requirements.service.match_bench`).
- A recruiter's refresh of one consultant or the whole bench.

Measured: 50 consultants against 1,000 open requirements in 8.3 s, with the AI answering each
batch after 0.2 s (`tests/modules/hotlists/test_timing.py`). At about 5 s per real Claude call
the first full run is about 70 s; later runs reuse unchanged assessments.

## Endpoints (under `/api/v1`)

| Method | Path | What |
|---|---|---|
| GET | `/hotlists` | `owner` (`me`, `unassigned` or a user id), `q`, `limit`, `offset` → each marketable consultant with their counts, latest run and top 5, plus `refreshing` |
| POST | `/hotlists/refresh` | 202; refreshes every marketable consultant. 409 while a refresh is pending |
| GET | `/candidates/{id}/hotlist` | `status` (repeat), `limit`, `offset` → the consultant, latest run, `stale`, counts and items |
| POST | `/candidates/{id}/hotlist/refresh` | 202; 409 if the consultant isn't being marketed or a refresh is queued |
| PATCH | `/hotlist-items/{id}` | `{status: new / shortlisted / rejected, rejection_reason?, rejection_note?}`; rejecting needs a reason |

## Activities

`hotlists.requested` (`trigger`, `consultants`), `hotlist_run.completed`, `hotlist_run.failed`,
`hotlist_item.shortlisted`, `hotlist_item.rejected` (`reason`), `hotlist_item.reset`.

## Files

`ranking.py` (pure ranking), `rerank.py` (the AI), `pipeline.py` (a batch, in the worker),
`service.py` (queueing, reading, decisions), `tasks.py` (`hotlists.generate`, `hotlists.daily`).
The bench filters live in the matching module: `matching/terms.py` (what the filters read) and
`matching/fit.py` (the filters).
