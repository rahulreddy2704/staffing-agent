# ATS Integrations (C11)

Connection management and shared candidate/job import are implemented. Live Bullhorn,
Ceipal, and JobDiva transports and outbound delivery remain unimplemented; configured
credentials never count as verified connectivity. `ATS_USE_FAKES=true` enables test adapters.

## Pull behavior

- Adapters supply normalized `CandidateUpdateIn` profile fields or `JobCreateIn` fields.
  Candidates require `full_name`; jobs require `title`. Unknown fields fail validation.
- Candidate identity matching reuses existing email, phone, LinkedIn and corroborated-name
  deduplication. Imported profiles preserve recruiter edits, union contact/skill lists,
  retain opt-outs and do-not-use flags, and never grant SMS consent.
- Jobs remain drafts until recruiter activation. Updates preserve recruiter-edited fields.
- External IDs link to real tenant records. Unchanged hashes skip repeat writes; historical
  links with missing local records are repaired. Changed candidates queue embeddings.
- Invalid records roll back independently and produce sanitized failure messages. Failed
  runs retain their checkpoints for retry. Candidate/job pagination cursors are separate;
  the watermark advances only when both streams finish successfully.
- A nonblocking transaction advisory lock serializes each connection without leaking
  session locks. All connection and record mutations write activity events.

## Storage and limitations

`ats_connections` stores encrypted credentials, settings and checkpoints; `ats_runs` stores
counts/errors; `ats_external_links` maps provider IDs to local records. Deleting a connection
removes its links/runs and retains imported candidates/jobs.

Existing source enums have no ATS value. Imports use candidate `csv_import` and job `manual`
buckets; external links and `*.ats_synced` activity metadata carry provider provenance.
A dedicated source value requires a future migration. Unlinked jobs are deduplicated only
by provider external ID, never by a potentially ambiguous title.

Provider authentication, API mappings, push payloads, scheduling and live contract checks
still require implementation against provider documentation and test accounts. No queued
submittal/activity/note delivery is claimed by this module.
