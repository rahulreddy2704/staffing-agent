import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests run against an already running stack (web + api + db).
 * No webServer is started here. Point E2E_BASE_URL at the web app if it isn't on :3000.
 */
export default defineConfig({
  testDir: "./tests/e2e",
  // A second local run must not delete traces still being written by the first.
  outputDir: process.env.CI ? "test-results" : `../../var/browser-testing/playwright-${process.pid}`,
  fullyParallel: true,
  // Local browsers share memory with the API and Next.js; run one at a time to avoid
  // starving the application on development laptops. CI has dedicated runners.
  workers: process.env.CI ? 2 : 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  // Generous limits: against `next dev`, the first visit to each route compiles it.
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
