# 011: Hotlists: the whole bench, shared filters, decisions that stick (BS3)

**Status:** accepted (BS3, 2026-10-03).

## Decisions

### Score the whole marketable bench, with no retrieval cut-off

A bench is tens to a few hundred people, so a requirement's run filters every marketable
consultant in Python and scores each one. C3's vector and keyword retrieval would cap the pool
and could miss someone. A hotlist does the same in the other direction: every open job order the
consultant passes the filters for is scored, with the consultant's skill evidence prepared once.
50 consultants against 1,000 open requirements take about 5 seconds of rules scoring.

### One set of filters for both directions and for BS4

`hotlists/fit.py` holds the bench hard filters (visa and tax terms under rule 17, rate,
location, still open). Requirement matching, hotlists and BS4's checklist all call it, so a
consultant never shows on a hotlist for a job that the checklist then blocks. Unknown values
pass with a flag, as in C3: a missing visa shouldn't hide a strong consultant.

### Rule 18 is a filter here too

A consultant already sent to an end client or a role (BS2's dedupe group), through any vendor,
isn't offered it again: `submitted` in the run's exclusions. The requirement they were applied
to keeps them, with the match marked `applied` (a new match status), so the Matches tab moves
them from Ranked to Applied. BS5's locked check is still what stops a send.

### Batches, debounced refreshes, reused assessments

Runs requested together share a batch, and one task ranks it: the open jobs are loaded once,
and the AI calls go out in parallel outside any transaction. A job's match run refreshes the
agency's hotlists two minutes later, so a source run bringing 40 requirements refreshes once.
An AI assessment is reused while the prompt, profile and job are unchanged.

### Decisions stick

As with matches, a refresh updates score and rank but never the recruiter's decision, and a
rejected job never returns to that consultant's list.

## Defaults chosen without a review

- Both requirements and client job orders are on a hotlist; on-hold jobs aren't.
- 15 jobs per list; the AI reranks the top 20.
- The morning run is at 11:00 UTC (6 am US Eastern).
- The recruiter-picks check reuses C3's reviewed evaluation set through the bench path (50 of 50
  picks in the top 10, ranked by rules). A bench-specific set from the agency is the next check.
