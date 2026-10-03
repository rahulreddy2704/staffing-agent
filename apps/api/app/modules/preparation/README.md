# preparation module (BS4)

The Prepare & Verify panel: the checks, the consultant's consent (RTR) and the tailored resume
for one consultant and one requirement. It's step 1 of the Apply sheet; BS5's Apply refuses
until the latest checks pass or a recruiter overrides the failures.

## The checklist (`checks.py`)

Nine checks, in this order, each passed, failed or unknown with a one-line reason:
visa, tax terms, rate, location (the bench filters, `hotlists/fit.py`), not already submitted to
this end client through any vendor (rule 18, `submissions.duplicates.find_duplicate`), resume
uploaded within 60 days, consent and right to represent recorded, must-have skills shown on the
resume, requirement still open. Unknown doesn't block; failed does.

**Overrides.** A recruiter accepts the current failures with a reason (at least 5 characters),
logged with their name. A re-check keeps the override only for failures that are exactly the
same; a new or changed failure blocks again (`readiness.py`).

## Tailoring (`sections.py`, `tailoring.py`, `trace.py`, `changes.py`)

- The base resume (the latest parsed one) is split into numbered pieces: summary sentences,
  each role's bullets and environment line, projects.
- **Rules mode** (no AI): skills with the must-haves first, bullets most relevant first; no word
  changes.
- **AI mode**: Claude may reword a bullet or write summary sentences citing the pieces they come
  from. Every line goes through `trace.check()` against those pieces: a skill, employer, title,
  date, number, certification, degree or claim ("led", "senior", "certified") that the source
  doesn't have is refused with the reason, and the original wording stays (rule 14).
- Titles, employers, dates, education and certifications are copied from the parse, never
  written by the AI.
- Recruiter edits (summary, skill order, bullet wording, hiding pieces) go through the same check.
- **Done-when check:** 20 fixture resumes against requirements asking for skills they lack, with
  a model that tries to add skills, employers, years, percentages and certifications. Zero
  invented items, checked by an independent checker (`tests/modules/preparation/
  tailoring_eval.py`); 100 honest rewordings kept, 135 additions blocked. The same 20 with real
  Claude: `make eval-tailoring` (needs `ANTHROPIC_API_KEY`).

## What goes out

The newest **approved** tailored resume, rendered as DOCX with the agency template
(`export.py`; PDF is also offered for download). Without one, BS5 sends the consultant's own
resume. An approved resume can't change; tailor again to edit.

## Endpoints (under `/api/v1`)

| Method | Path | What |
|---|---|---|
| GET | `/jobs/{job}/candidates/{c}/preparation` | The panel: consultant, job, base resume, tailored resume, verification, RTR, readiness |
| POST | `/jobs/{job}/candidates/{c}/preparation` | Open the panel: records a verification, starts tailoring if there's none |
| POST | `/jobs/{job}/candidates/{c}/verifications` | Check again |
| POST | `/verifications/{id}/override` | `{reason}`; only the latest verification with failures |
| PUT / DELETE | `/jobs/{job}/candidates/{c}/rtr` | `{method, note?}` / withdraw |
| POST | `/jobs/{job}/candidates/{c}/tailored-resumes` | Tailor again (202) |
| GET / PATCH | `/tailored-resumes/{id}` | Read / edit a draft (`summary`, `skills`, `bullets`, `hidden`) |
| POST | `/tailored-resumes/{id}/approve` | The newest draft only |
| GET | `/tailored-resumes/{id}/download?format=docx` or `pdf` | Without contact details |

## Activities

`verification.recorded`, `verification.overridden` (`reason`, `checks`), `rtr.confirmed`,
`rtr.withdrawn`, `tailored_resume.requested`, `.generated`, `.edited`, `.approved`, `.failed`.
