# 012: Prepare & verify: traced tailoring, overrides that expire, the panel opens Apply (BS4)

**Status:** accepted (BS4, 2026-10-03).

## Decisions

### Every tailored line must trace to the base resume

Rule 14 says tailoring may reword, reorder and emphasize only. A prompt instruction isn't
enough, so the output is checked:
- The base resume is split into numbered pieces, and the AI rewrites a piece or writes summary
  sentences that cite the pieces they come from.
- `trace.py` refuses any line with a skill, employer, title, date, number, certification,
  degree or claim word ("led", "senior", "certified") that its cited pieces don't contain.
- Titles, employers, dates, education and certifications aren't written by the AI at all; they
  come from the parse.
- A refused line keeps its original wording and is shown under "Left out" with the reason.
  Recruiter edits go through the same check.

The Done-when check uses a separate checker that shares no code with `trace.py`, so the guard
isn't grading itself, on 20 fixture resumes against requirements asking for skills they lack.

### A failed check blocks Apply until a recruiter overrides it

Each check is passed, failed or unknown with a reason. Unknown (a missing value) doesn't block.
An override needs a reason and is logged with the user. It covers exactly the failures it saw:
a later re-check keeps it only for identical failures, so a new problem blocks again.

### The panel is step 1 of Apply

BS5's Apply refuses a consultant who wasn't verified for the requirement, so the panel opens
first and Apply continues from it. The consent recorded there carries into the submission.

### Approval is optional

The newest approved tailored resume goes out (DOCX, for vendors who reformat). Without one, the
consultant's own resume is sent, and the panel says which. Requiring approval would stop a
recruiter whose consultant's resume needs no tailoring.

## Defaults chosen without a review

- A resume counts as fresh for 60 days.
- Rule 18 looks back over every submission (no time window).
