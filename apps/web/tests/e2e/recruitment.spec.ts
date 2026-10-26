import { expect, test } from "@playwright/test";

import { newOwnerAccount, sidebar, signUp, uniqueId } from "./helpers";

test("Recruitment is off for a new agency: its pages are hidden until an owner turns it on", async ({ page }) => {
  await signUp(page, newOwnerAccount(), { recruitment: false });
  await page.goto("/dashboard");
  const nav = sidebar(page);

  // Jobs, Inbox and Submittals are gone, the database is "Consultants", Bench Sales stays.
  for (const name of ["Jobs", "Inbox", "Submittals"]) {
    await expect(nav.getByRole("link", { name, exact: true })).toHaveCount(0);
  }
  await expect(nav.getByRole("link", { name: "Consultants", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Bench", exact: true })).toBeVisible();
  await expect(page.getByText("Connect a requirement source")).toBeVisible();
  await expect(page.getByText("Add your first job order")).toHaveCount(0);

  // A typed URL shows why, not an error.
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { name: "Recruitment is turned off" })).toBeVisible();
  await page.goto("/candidates");
  await expect(page.getByRole("heading", { level: 1, name: "Consultants" })).toBeVisible();

  // Outreach, pre-screen and submittal settings are hidden too.
  await page.goto("/settings/team");
  const tabs = page.getByRole("navigation", { name: "Settings" });
  for (const name of ["Outreach", "Pre-screen", "Submittals"]) {
    await expect(tabs.getByRole("link", { name, exact: true })).toHaveCount(0);
  }

  // Turn it on.
  const card = page.getByRole("region", { name: "Recruitment" });
  await expect(card.getByText("Recruitment is off")).toBeVisible();
  await card.getByRole("button", { name: "Turn on Recruitment" }).click();
  await expect(card.getByText("Recruitment is on")).toBeVisible();
  await expect(nav.getByRole("link", { name: "Jobs", exact: true })).toBeVisible();
  await expect(nav.getByRole("link", { name: "Candidates", exact: true })).toBeVisible();
  await page.goto("/jobs");
  await expect(page.getByRole("heading", { level: 1, name: "Jobs" })).toBeVisible();
});

test("a bench sales user sees the bench pages and no recruiting pages", async ({ page, browser, baseURL }) => {
  const owner = newOwnerAccount();
  const bench = { name: "Bea Bench", email: `bench-${uniqueId()}@example.com`, password: `Bench-pass-${uniqueId()}` };
  await signUp(page, owner); // Recruitment on: the role, not the switch, is what closes the pages

  await page.goto("/settings/team");
  await page.getByLabel("Email address", { exact: true }).fill(bench.email);
  await page.getByLabel("Role", { exact: true }).selectOption("bench_sales");
  await page.getByRole("button", { name: "Send invite" }).click();
  const inviteUrl = new URL(await page.getByLabel("Invite link", { exact: true }).inputValue(), baseURL);

  const context = await browser.newContext({ baseURL });
  try {
    const benchPage = await context.newPage();
    await benchPage.goto(`${inviteUrl.pathname}${inviteUrl.search}`);
    await benchPage.getByLabel("Your name", { exact: true }).fill(bench.name);
    await benchPage.getByLabel("Password", { exact: true }).fill(bench.password);
    await benchPage.getByRole("button", { name: "Accept invite" }).click();
    await expect(benchPage).toHaveURL(/\/dashboard$/);

    const nav = sidebar(benchPage);
    for (const name of ["Jobs", "Inbox", "Submittals"]) {
      await expect(nav.getByRole("link", { name, exact: true })).toHaveCount(0);
    }
    for (const name of ["Candidates", "Bench", "Hotlists", "Requirements", "Submissions"]) {
      await expect(nav.getByRole("link", { name, exact: true })).toBeVisible();
    }

    await benchPage.goto("/jobs");
    await expect(benchPage.getByRole("heading", { name: "Not available for your role" })).toBeVisible();
    await benchPage.goto("/settings/team");
    const tabs = benchPage.getByRole("navigation", { name: "Settings" });
    await expect(tabs.getByRole("link", { name: "Outreach", exact: true })).toHaveCount(0);
    await expect(tabs.getByRole("link", { name: "Mailbox", exact: true })).toBeVisible();
    await expect(benchPage.getByRole("region", { name: "Recruitment" })).toHaveCount(0);
  } finally {
    await context.close();
  }
});
