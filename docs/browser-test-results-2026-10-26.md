# StaffPilot browser test results 26 October 2026

## Remediation verified after the initial run

The user authorized repairs after the initial findings below. All 39 Playwright tests now
pass with no skips or retries; Cypress passes all five tests in both Chrome and Electron.
The web dependency audit reports zero vulnerabilities. Existing application changes made
by other work were preserved; these results describe the scoped remediation and its runs.

| Verification | Final result |
| --- | --- |
| Full Playwright suite on the rebuilt Docker web app on port 3000 | 39 passed, 0 failed, 0 skipped |
| Focused regression scenarios | 9 passed, 0 failed |
| Cypress Chrome 156 | 5 passed, 0 failed |
| Cypress Electron 146 | 5 passed, 0 failed |
| Backend pytest combined coverage, unique test databases | 1589 passing cases covered, 0 skipped, 0 unresolved failures/errors |
| Web typecheck, lint and production build | Passed |
| Backend Ruff check and format check | Passed; two formatting-only corrections |
| Extension typecheck, build and tests | Passed; 14 tests |
| npm dependency audit | 0 vulnerabilities |
| git diff --check | Passed |

Confirmed repairs:

- Hotlist shortlisting captured the previous filter in an action reload, overwriting the
  selected Shortlisted view. A current-view ref and pending-mutation guard now protect
  reloads; the test verifies the real shortlist-then-switch-to-Shortlisted flow.
- Application specs now complete the existing manual vendor sent/replied/confirmed gate.
  Consent, override, duplicate and download assertions remain. No vendor email is sent.
- The inbound-email E2E precondition now requests the API's actual `/api/v1/intake-address`
  path. The incorrect `/api/v1/jobs/intake-address` path was captured by the UUID job route.
  With the local inbound secret enabled, the email-to-draft scenario passes.
- Local schema drift left all three reactivation tables missing despite revision 0030.
  The original 0021 migration was replayed transactionally only after exact object,
  constraint and ownership checks. Indexes, RLS, grants, lookup and preserved match-row
  counts were verified. Standard migration 0031 then added the pending ingest marker.
- The isolated test API uses console delivery, eager tasks and the matching inbound-email
  test secret. Windows database connections use explicit IPv4. Local browser runs use one
  worker and unique artifact directories, avoiding resource and trace-file collisions.
  The main API container was recreated after setting its previously missing inbound
  secret; the rebuilt web container was then verified with the full browser suite.
- Next.js and eslint-config-next were patched to 16.4.3, shadcn to 4.22.1, and compatible
  transitives updated without forced overrides. No dependency was added by remediation.
- Backend verification found calendar OAuth states using the booking clock, producing
  immediately expired states when that clock lagged wall time. States now use OAuth's
  wall clock; a stale-booking-clock regression and 41 calendar tests passed. JWT expiry,
  tamper and ownership checks remain intact. Monitoring no longer passes Sentry's
  deprecated PII option; tests assert the resolved SDK policy still excludes user PII,
  AI inputs/outputs and local variables, with the existing scrubber unchanged.

The first backend run passed 1,185 cases before finding the calendar failure. A follow-up
run passed 379 cases and exposed a local-date mismatch in the dashboard test fixture;
that test now uses the app's UTC date, and all submissions cases were rerun. Combined
coverage reuses
1436 unchanged passing cases and adds
153 passing replacement/remaining cases. The 1,185 + 379 and 1,436 + 153 counts do not
reconcile (1,564 vs 1,589); the cause is unexplained in this record. A one-to-one assertion
maps every currently collected test to a passing JUnit case; this is combined evidence,
not a claim that one fresh full-suite invocation passed. Raw `backend-first.xml`,
`backend-continuation-1.xml` and `backend-remaining.xml` are preserved beside
`backend-coverage.json` and the merged XML.

Evidence artifacts are in `var/browser-testing`: `playwright-main-final.json`, Cypress JUnit
XML, `backend-results.xml`, `extension-results.json` and `audit-final.json`. Native commands
and prerequisites are documented in [browser testing](browser-testing.md). Independent
code/correctness/scope review found no unresolved material defect. Live provider,
production deployment and staging load checks remain outside this local remediation.

## Initial verification evidence

The requested repositories were downloaded and StaffPilot was tested using its existing
Playwright suite and a new Cypress suite. This is local test evidence, not release approval.
Application code and existing browser specs were preserved.

## Reference checkouts

| Repository | Local checkout | Commit |
| --- | --- | --- |
| Cypress Real World App | `C:\Users\apurr\source\repos\cypress-realworld-app` | `0729f68ac220f7cda4ad09c5693dba11d7c532c6` |
| Microsoft Playwright | `C:\Users\apurr\source\repos\playwright` | `e14be57ce6162c2ef588a8e63238f1d07c470712` |

The checkouts are reference source, outside StaffPilot. The payments app's own specs are
specific to its sample backend and were not pointed at StaffPilot. Installed test runners
are Cypress 16.2.0 and StaffPilot's existing Playwright dependency.

## Commands and outcomes

Commands below ran from `apps/web` against the existing local development stack on port
3000, backed by the API on port 8000. Tests create synthetic records in the local database.

| Command | Outcome |
| --- | --- |
| `npm.cmd run check` | Passed: TypeScript and ESLint |
| `npx.cmd playwright install chromium` | Passed: browser prerequisite installed |
| `npm.cmd run test:e2e -- --reporter=list` | Failed: 22 passed, 17 failed, 39 total; 8.4 minutes |
| `npm.cmd run test:cypress` | Failed: 3 passed, 2 failed, 5 total; Electron 146 |
| `npm.cmd run test:cypress -- --browser chrome` | Passed: 5 passed, 0 failed; Chrome 156; 18 seconds |
| `npm.cmd audit --json` | 11 existing advisory nodes: 3 moderate, 7 high, 1 critical; existing package versions unchanged |
| `git diff --check` | Passed |

The initial Playwright launch could not find its Chromium binary. The reported 22/17
counts are from the subsequent actual browser run after installing Chromium. Initial
Cypress execution overlapped part of the Playwright run; Chrome verification was started
after Playwright finished. The local machine reported under 1 GB free memory during
verification, so resource pressure may affect timing. It does not explain every failure.

## Playwright failures

Screenshots, traces and detailed errors are retained under `apps/web/test-results`.
The following are observations; root causes were not established by this testing task.

| Spec | Failed | Observed failure |
| --- | ---: | --- |
| analytics | 4 | Clearing filters left date query parameters; other scenarios timed out, including navigation to `/jobs/new` |
| hotlists | 1 | Expected Shortlisted state did not appear |
| jobs | 1 | Inbound email response was unsuccessful |
| matching | 1 | Expected ranking result did not appear |
| outreach | 1 | Action timed out after 180 seconds |
| pilot | 2 | Password/team and export/delete scenarios timed out |
| prepare | 2 | Actions timed out |
| prescreen | 1 | Incoming-text simulation did not show the expected Received confirmation |
| requirements | 1 | Scenario timed out |
| submissions | 2 | Import mapping and SMTP server controls were not found before timeout |
| tracker | 1 | Apply a consultant button was not found before timeout |

Passing coverage included all four authentication tests, both bench tests, both candidate
tests, both follow-up tests, invites, two job tests, both legal tests, draft-job matching,
public legal links, both Recruitment tests, sources and both submittal tests.

## Cypress first run

Signed-out redirect, rejected credentials and CSV import into the bench passed. The
signup/dashboard scenario reached the dashboard but could not find Sign out after opening
the account menu. The Recruitment scenario failed on an uncaught application exception:
`Failed to execute 'measure' on 'Performance': 'JobsPage' cannot have a negative time stamp.`
The stack points into Next.js's compiled React server component development performance
instrumentation. Exceptions remain visible to Cypress. The signup test now navigates from
onboarding through the sidebar, retaining the hydrated application shell.

## Cypress Chrome verification

All five tests passed on the isolated Chrome 156 rerun: signed-out redirect, signup and
dashboard activity with logout/login, rejected credentials, Recruitment switching and
CSV import into the bench with persistence after reload. No retries, skipped tests or
exception suppression were used. This supersedes the first run for the current Cypress
suite, without establishing the cause of the earlier development-mode exception.

## Limits and review

One development dependency was added at the user's explicit request. Upgrades listed in Remediation (Next.js 16.4.3, shadcn 4.22.1, and the one dev dependency)
were the only version changes. Independent code/correctness review found and repaired three selector
mistakes, then reported no unresolved material code defect. Runtime failures above remain
open and belong to the StaffPilot maintainers for diagnosis.

Backend, extension, production build, load tests and live providers were not run for this
browser testing task. Docker is not available on PATH (PATH issue during the browser-only task;
the rebuilt container was used for the remediation run). No deployment or live-provider
validation is claimed. See [browser testing](browser-testing.md) for rerun commands.
Lines 16-19 are from the remediation run; the paragraph above scopes the later browser-only task.
