# Runbook: a recruiter says a match is bad

**When:** a recruiter or consultant says a consultant was matched to a requirement they don't
fit, or a fit was missed. **Who:** the bench lead triages; the engineer on call handles anything
that breaks a guarantee. **Principle:** a bad match is handled by the recruiter's rejection
with a reason, which feeds the record. A consultant shown a role they're blocked from is a
guarantee breach, and it is handled as an incident.

## Step 1: Classify it (2 minutes)

Open the requirement and its **Matches** panel (a section on the requirement page), and the
consultant's row. Check the consultant's work
authorization and tax terms against the requirement's.

| Finding | Class | Go to |
|---|---|---|
| Consultant is shown, but their work authorization or tax terms block the role | **Guarantee breach** (visa and tax are hard filters) | Step 2 |
| Consultant is shown, the terms allow it, and the fit is weak (skills, seniority, rate, location) | **Ranking complaint** | Step 3 |
| Consultant is not shown, but they fit | **Missed match** | Step 4 |
| The recruiter's complaint is about a duplicate send | **Duplicate complaint**: check the trust trail for the send (see the [onboarding](onboarding.md) verify step) | Step 5 |

## Step 2: Guarantee breach (treat as an incident)

1. Stop the bleeding: reject the consultant on that requirement in the Matches panel, with reason
   `work_authorization` (or the reason that fits). Don't delete the match, so the record stays.
   If the bench Hotlists page also lists that consultant for that role, remove it there too
   (`PATCH /api/v1/hotlist-items/{id}`). This runbook has not verified that action's exact effect,
   so check it in the app before you rely on it.
2. If anything was sent to a vendor, don't send anything more for that pair. Tell the bench lead.
3. Reproduce it in a test before you fix it. The hard filter is tested in
   `apps/api/tests/modules/hotlists/test_bench_filters.py`. Add a case with the failing data, watch
   it fail, then fix.
4. Ship the fix with the test, and record it in the Build Status. Tell the agency owner what
   happened, which consultants and requirements it touched, and what changed.

## Step 3: Ranking complaint

1. The recruiter rejects the match with a **reason** (the list is in the app: missing skills, not
   enough experience, rate too high, location, work authorization, not available, not
   interested, other). For `other`, a note is required, so write one that says what was wrong.
2. Don't edit the consultant's data to make the match fit. Their record should describe them
   accurately; a changed skill or rate is a change to the truth, not a way to pass a filter.
3. Look at the reasons the match gave (the match's explanation). If the same reason keeps
   showing for the wrong cases, log it as a ranking issue for the bench lead, with three
   example pairs. Don't tune the ranking on one complaint.
4. Only retune after several complaints point the same way, and only with the evaluation scripts
   (`scripts/eval_matching.py`) run before and after.

## Step 4: Missed match

1. Confirm the consultant is on the bench, available, and not blocked by the hard filters. A
   consultant who is not on the bench, or whose work authorization the role excludes, won't be
   shown. A blank work authorization is not hidden: on a role that restricts visa, the match
   shows "Visa not on file" to confirm. Ask the recruiter to confirm it and record the
   authorization on the consultant. That is a data fix, not a ranking fix.
2. Run matching again for the requirement. In the Matches panel, press **Match the bench** the
   first time and **Re-run matching** after that. The button appears only while the requirement is
   active or on hold, so activate or reopen a draft or closed requirement first. A new requirement
   or a changed consultant may need a fresh run.
3. If the consultant still doesn't appear and the filters pass, it is a ranking or pipeline fault:
   treat it as a bug with the requirement ID, the consultant ID, and the run ID.

## Step 5: Duplicate complaint

1. Find the submission and open its **Trust trail**. It shows the duplicate check recorded at the
   send ("clear") and the earlier send, if any.
2. If the trail shows a second send to the same end client, that is a guarantee breach: follow
   Step 2.
3. If the trail shows the check was clear and the recruiter thinks it's a duplicate, the end
   client's name is probably written differently. Check the end client on each requirement, then
   record the case for the bench lead.

## Close it

- Tell the complainant what was done, in one or two sentences.
- Record the case in the change record (see the key-rotation runbook for where that is): class, consultant and requirement IDs (not names in
  shared channels), action, and whether a test was added.
- A guarantee breach is closed only when its regression test is merged.
