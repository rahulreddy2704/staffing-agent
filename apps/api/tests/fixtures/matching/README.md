# Matching evaluation set (C3)

Ten job orders, a shared pool of 220 candidates and a reviewer's top five picks for each job. It
backs the C3 acceptance test in docs/PROJECT_PLAN.md: "On 10 test jobs, the recruiter's top-5 pick
is in the system's top 10 at least 70% of the time", i.e. at least 35 of the 50 picks rank in the
engine's top 10 for their job.

- `jobs.json`: the job orders m01-m10 (Java, ICU nursing, data engineering, forklift, DevOps,
  accounts payable, medical coding, CNC machining, QA automation, CNA).
- `candidates.json`: the pool. 12 people per job family (5 picks, 4 near misses who pass the
  hard filters but are clearly weaker, 3 strong people the hard filters must remove), 15 more
  in-state distractors for each onsite or hybrid job (m01, m02, m04, m06, m08, m10: adjacent
  roles, juniors, people missing two or more must-haves, a few keyword-stuffed resumes) and 10
  people in unrelated occupations. `resume_text` is built from the structured fields.
- `picks.json`: the top five for each job, best first, with a note on why.

Eligible after the hard filters (the pool the engine ranks): m01 30, m02 27, m03 199, m04 26, m05 200, m06 26, m07 127, m08 26, m09 182, m10 25. Without the extra
distractors an onsite job had only 10-15 eligible candidates, so a top 10 was nearly automatic.

**The picks are a stand-in.** They were written with the fixture by its author, not by a
recruiter. Replace them with a real recruiter's review before treating the score as final.

Every pick passes the hard filters: status active; reachable (not opted out of email with no
SMS opt-in); work authorization allowed or unknown; same state as an onsite or hybrid job, or no
state; rate unknown or at most 10% over the pay max (2080 hours a year), or at most the bill rate
when the job has no pay max.

Deliberate difficulty: skill synonyms ("K8s", "Postgres", "Three-Way Matching", "Registered
Nurse"), must-haves that appear only in a resume bullet, keyword-stuffed junior resumes, unknown
work authorization on restricted jobs, no location on remote jobs, and two people who fit two
families (c031 Java and QA, c058 data and DevOps). Names are varied and unrelated to fit.

Everything is fictional: companies are invented, emails use example.com and phones use 555-01XX.

## Regenerate

Edit `scripts/matching_fixture_data.py` (jobs, picks) or `scripts/matching_fixture_*.py`
(candidates), then from the repo root run:

    python scripts/generate_matching_fixtures.py

It rewrites these four files and checks them. Reruns are byte-identical.
