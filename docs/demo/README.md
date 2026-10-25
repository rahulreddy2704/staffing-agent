# Bench Sales demo: screens and concept mockups

Two sets of visuals for the Bench Sales demo:

- **Real screens** (`screens/`): PNGs of the running app, seeded demo data, at 1440×900 and 390×844 (`-mobile`).
- **Concept mockups** (`mockups/`): static HTML for screens that are not built yet. Each one carries a "Concept, not built" tag. Open the HTML file directly in a browser. `styles.css` holds the app's tokens and component styles.

No application code was changed. The capture script is `scripts/demo-screens/capture.js` and is git-ignored with its folder. Nothing is committed.

## Real screens

| # | File | Screen | What it shows | Built / state |
|---|---|---|---|---|
| 01 | `01-bench.png` | `/bench` | Consultants by status tabs, visa and tax terms, days on bench. Two "Visa expires in N days" warnings (scrolled into view). | Built. Visa-expiry warning shown. |
| 02 | `02-settings-sources.png` | `/settings/sources` | Requirement sources: one source (email inbox) is Off; recent postings list. | Built. **Data problem**, see below. |
| 03 | `03-requirements.png` | `/requirements`, C2C only tab | Five C2C roles, each with terms badges and the posting's vendor. | Built. **No "{n} vendors" card** (each role has one vendor), so the grouped-duplicates state is not in the data. |
| 04 | `04-requirement-matches.png` | `/requirements/[id]` | Terms (C2C, visa acceptance), How to apply, Bench matches panel. | Built. **Empty**: "Ranked 0 of 11 eligible consultants". No score tiles, skill chips, strengths or gaps to show. See AI. |
| 05 | `05-hotlists.png` | `/bench/hotlists` | One card per consultant with new/shortlisted counts and "No open job fits right now". | Built. **Empty**: no hotlist items. |
| 06 | `06-hotlist-detail.png` | `/bench/hotlists/[id]` | Hard filters at work: "Listed 0 of 14 open jobs that fit. Left out: 1 rate above the ceiling, 2 visa not allowed." | Built. Shows the hard filters, but no job cards. |
| 07 | `07-apply-checks.png` | Apply sheet, step 1 of 2 | The 9 checks (visa, C2C / tax terms, rate, location, not already submitted, resume updated, consent, must-haves, requirement open). Two fail: consent not recorded, and the requirement lists no must-haves. | Built. Honest state: "Continue to apply" stays disabled until consent is recorded. |
| 08 | `08-base-vs-tailored.png` | Apply sheet, tailored resume section | Base vs tailored resume, "Reordered only", "Approved by Olivia Owner", Word / PDF / Tailor again. | Built. **Fallback**: "AI tailoring is off (no API key)", summaries show "No summary". |
| 09 | — | Apply screen, "Email the vendor" form | Not captured. | **Could not reach.** Step 2 needs consent recorded by a person, and I did not record it. Nothing was sent. |
| 10 | `10-submissions.png` | `/submissions` | Empty state: "Nothing submitted yet". | Built. **Empty**: no submissions in the demo data, so the six-column board does not appear. |
| 11 | `11-bench-dashboard.png` | `/bench/dashboard` | Stat tiles, amber alert for 26 consultants with no submissions in 3 days, bench and owner tables. | Built. Numbers are zero or "—" for submissions, interview rate and placement rate. |

Mobile versions exist for every captured screen.

## Mockups (built 2026-10-25; the HTML files are the original designs)

| File | Screen | Concept it shows | Built / concept |
|---|---|---|---|
| `mockups/A-requirement-sources.html` | Requirement sources, with pull status | "Last pull 12 min ago · next in 48 min", "+3 new this hour", per-source health (OK, Failing with reason, Off), "New" marks on recent postings. Based on the built `/settings/sources` layout. | Built (2026-10-25) |
| `mockups/B-requirement-contact-vendor.html` | Requirement page with a Contact vendor step | Vendor name and email, template message, status track: Not contacted → Emailed → Replied → Confirmed open. Apply stays disabled until the vendor confirms. Based on the built requirement page. | Built (2026-10-25) |
| `mockups/C-consultant-confirmation.html` | Consultant confirmation sheet, plus consultant phone view | Recruiter sheet: send the JD by text or email, checklist for Location, Work type, Pay rate, Availability (Yes / No / Negotiating), notes, Ready to submit. Consultant view: quick-question chat on a phone, modelled on `/s/[token]`. | Built (2026-10-25) |
| `mockups/D-my-day.html` | "My day" for a bench recruiter | New matches for my consultants, consultants waiting on my reply, vendors with no reply in 48 h, submissions today against a target. | Built (2026-10-25) |

## Concepts covered

| Concept | Where it is shown |
|---|---|
| Bench (consultants, status, days on bench) | 01, 11 |
| Hard filters (visa, tax terms, rate, location) | 06 (left-out reasons), 07 (checks), 01 (visa warning) |
| Grouped duplicates (one role, several vendors) | Not in the demo data. 03 has the cards, but no "{n} vendors" role. |
| Match reasons (score, strengths, gaps) | Layout in 04. Empty in the data. |
| The 9 checks | 07 |
| Truthful resume (base vs tailored, no new facts) | 08 (fallback: reordered only) |
| Human submit (nothing sent without a click) | 07 (consent gate), 09 not captured, 10 empty |
| Tracking (submissions, reply, dashboard) | 10, 11 (empty), `mockups/D-my-day.html` (built 2026-10-25) |
| Vendor contact step (new) | `mockups/B-requirement-contact-vendor.html` (built 2026-10-25) |
| Consultant confirmation (new) | `mockups/C-consultant-confirmation.html` (built 2026-10-25) |
| Requirement sources health (new) | `mockups/A-requirement-sources.html` (built 2026-10-25) |

## Needs AI keys or data (fix before recording)

**AI is off in this stack.** These are fallbacks, not bugs in the screens:

- Requirement page: red banner "AI parsing isn't set up". All five roles show "Skills not read".
- Bench matches: "Ranked 0 of 11 eligible consultants", so no score tiles, skill chips, strengths or gaps.
- Hotlists: no job fits any consultant.
- Apply step 1: "AI tailoring is off (no API key)"; resume summaries are "No summary".

Check the API container's environment for the Anthropic key. `.env` has an entry, but the running container may not have it. Restart the containers after editing `.env` (per the setup notes). I did not print any key values.

**Demo data problems:**

- Requirement titles carry test suffixes, for example "Java Developer 1792232740227-opizhc". Use cleaner seeded roles, or rename them before recording.
- Each role has one vendor, so there is no grouped-duplicate card.
- Requirement sources: the email inbox is Off. Its "Recent postings" list shows a template email ("[Job Title, e.g., Senior Java Developer]") and Google security alerts as postings. Do not present these as real pulls.
- Submissions: none. The board, submission counts and the bench dashboard's interview and placement rates are empty or zero.
- Consent: no consultant has consent recorded on the Apply path, so step 2 and the "Email the vendor" form cannot be reached. Recording consent is a person's action and must not be faked for a demo.

**State change I made:** Recruitment is now **off** for Demo Staffing (Settings → Team), so the sidebar shows Consultants and the Bench Sales section only. To revert, go to Settings → Team and click "Turn on Recruitment".

## Not done

- `make dev`: not run. The stack was already up (web, API, worker, beat, Postgres and Redis healthy for 23 hours). `make web-reset` was not needed, since nested routes loaded.
- Screen 09 (Email the vendor form): see above.
- Build Status.docx and `repomix`: not updated, since this task asked for demo outputs only.
- Nothing committed. Git HEAD moved to `bf6ef57` ("chore(repo): move root docs into docs/") during this session. I did not make that commit.
