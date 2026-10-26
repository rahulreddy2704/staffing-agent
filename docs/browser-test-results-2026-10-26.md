# StaffPilot browser test results 26 October 2026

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

One development dependency was added at the user's explicit request. No existing package
versions were changed. Independent code/correctness review found and repaired three selector
mistakes, then reported no unresolved material code defect. Runtime failures above remain
open and belong to the StaffPilot maintainers for diagnosis.

Backend, extension, production build, load tests and live providers were not run for this
browser testing task. Docker is not available on PATH. No deployment or live-provider
validation is claimed. See [browser testing](browser-testing.md) for rerun commands.
