# Browser testing

StaffPilot has two complementary browser suites: Playwright covers the existing workflows;
Cypress adds five checks for authentication, fresh agency setup,
Recruitment switching and importing a consultant into the bench.

Start the local development stack first (`make dev`, or the native web/API/database setup).
Both suites use `http://localhost:3000` by default. Set `E2E_BASE_URL` to test another local
development instance. Tests create synthetic agencies and candidate records that persist
in that development database. Use a development stack with signup enabled and a sufficient
authentication rate limit; never point these suites at production.

Apply migrations before testing. The email-intake test expects `INBOUND_WEBHOOK_SECRET`
on the API to match `E2E_INBOUND_SECRET` on the runner (default
`e2e-inbound-secret-0123456789abcdef0123`, a local test value). Use console email and SMS
delivery and either a running Celery worker or `CELERY_TASK_ALWAYS_EAGER=true`. Native
test servers should use `AUTH_RATE_LIMIT_PER_MINUTE=600`; production retains its normal
limit. The tailored-resume browser scenario needs the demo agency from `make seed`.

Run the browser suites sequentially. Playwright uses one local worker to leave memory for
the app; CI uses two. Local traces/screenshots use unique folders under
`var/browser-testing/playwright-<process id>` so another test run cannot delete active
artifacts. CI keeps the standard `apps/web/test-results` directory.

From `apps/web`:

```powershell
npm.cmd ci
npx.cmd playwright install chromium
npm.cmd run test:e2e
npm.cmd run test:cypress -- --browser chrome
npm.cmd run test:cypress
npm.cmd run test:cypress:open
```

Cypress's verified run used installed Chrome (`--browser chrome`); install Chrome before
using that command. The default command uses bundled Electron, which is deprecated by
Cypress 16. Both browsers passed after remediation. The results file records the final run
against the rebuilt Docker web app on port 3000; the production-build steps below (port 3100)
are separate and are not the run recorded there.
Cypress captures screenshots of
failures in `apps/web/cypress/screenshots`; generated screenshots and videos are ignored
by Git. Neither suite needs Cypress Cloud or a recording key. API setup uses the web
origin so its session cookies reach the Next.js routes. Product exceptions fail tests.

Reference repositories downloaded outside StaffPilot:

- `C:\Users\apurr\source\repos\cypress-realworld-app`
- `C:\Users\apurr\source\repos\playwright`

The Cypress Real World App is a payments demonstration, so its payment fixtures, database
reset and payment-specific tests are not run against StaffPilot. The StaffPilot Cypress
suite uses its real APIs, independent tests, network assertions and retrying DOM assertions.
Playwright's source repository is a reference checkout; StaffPilot runs the published
`@playwright/test` dependency against its own `tests/e2e` specs.

## Native Windows verification

Use explicit `127.0.0.1` for local PostgreSQL hosts when `localhost` incurs an IPv6
connection delay. Preserve the rest of the configured database URL. For concurrent backend
runs, set `TEST_DATABASE_URL` and `TEST_DATABASE_ADMIN_URL` to the same unique database
name ending in `_test`; the fixture resets that database.

The verified production build ran on port 3100 and forwarded to a separate development API
on port 8001, leaving the regular app ports available. Set the API's `WEB_APP_URL` and
`PUBLIC_API_URL` to `http://localhost:3100`, with the safe test settings above. Set
`API_INTERNAL_URL=http://127.0.0.1:8001` before building the web app, then run:

```powershell
npm.cmd run build
npm.cmd run start -- --hostname 127.0.0.1 --port 3100
```

In the test terminal:

```powershell
$env:E2E_BASE_URL='http://localhost:3100'
npm.cmd run test:e2e
npm.cmd run test:cypress -- --browser chrome
```

Vendor application tests record the synthetic manual vendor exchange before opening Apply.
They do not send vendor email, bypass confirmation, or relax consent and duplicate checks.
