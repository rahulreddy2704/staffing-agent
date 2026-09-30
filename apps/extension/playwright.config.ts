import { defineConfig } from "@playwright/test";

/**
 * The extension's tests: pure logic, a static no-auto-submit check, and the built extension
 * loaded in Chromium against fixture job sites and a mock StaffPilot API. globalSetup builds
 * the test variant (dist-test/, allowed to call the mock on 127.0.0.1).
 */
export default defineConfig({
  testDir: "./tests",
  globalSetup: "./tests/global-setup.ts",
  // Each extension test launches its own browser profile.
  workers: 2,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
});
