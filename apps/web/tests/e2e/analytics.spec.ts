import { expect, test, type Browser, type Page } from "@playwright/test";

import { newOwnerAccount, sidebar, signUp, uniqueId } from "./helpers";
import { importCandidates, newActiveJob } from "./outreach-setup";

// The numbers themselves are proven against a hand count in apps/api/tests/modules/analytics.
// The browser checks the page: who sees which view, the filters, the funnel on live data, the
// recruiter's queue and the CSV links.
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ana,Silva,ana.silva@example.com,(214) 555-0111,Java Developer,Dallas,TX,"Java, Spring Boot"',
  'Ben,Okafor,ben.okafor@example.com,(214) 555-0112,Software Engineer,Plano,TX,"Java, React"',
].join("\n");

/** Invites a teammate through Settings and accepts the invite in a second browser context. */
async function teammate(page: Page, browser: Browser, baseURL: string | undefined, role: "recruiter" | "bench_sales") {
  const person = { name: "Riley Recruiter", email: `${role}-${uniqueId()}@example.com`, password: `Team-pass-${uniqueId()}` };
  await page.goto("/settings/team");
  await page.getByLabel("Email address", { exact: true }).fill(person.email);
  await page.getByLabel("Role", { exact: true }).selectOption(role);
  await page.getByRole("button", { name: "Send invite" }).click();
  const inviteUrl = new URL(await page.getByLabel("Invite link", { exact: true }).inputValue(), baseURL);

  const context = await browser.newContext({ baseURL });
  const theirs = await context.newPage();
  await theirs.goto(`${inviteUrl.pathname}${inviteUrl.search}`);
  await theirs.getByLabel("Your name", { exact: true }).fill(person.name);
  await theirs.getByLabel("Password", { exact: true }).fill(person.password);
  await theirs.getByRole("button", { name: "Accept invite" }).click();
  await expect(theirs).toHaveURL(/\/dashboard$/);
  return { page: theirs, close: () => context.close() };
}

test.describe("analytics", () => {
  test("the agency view starts at zero and its filters, presets and CSV links work", async ({ page }) => {
    await signUp(page, newOwnerAccount());

    await sidebar(page).getByRole("link", { name: "Analytics", exact: true }).click();
    await expect(page).toHaveURL(/\/analytics$/);
    await expect(page.getByRole("heading", { name: "Analytics", level: 1 })).toBeVisible();
    await expect(page.getByText("Days are counted in UTC.")).toBeVisible();

    const tiles = page.getByRole("region", { name: "Headline numbers" });
    await expect(tiles.getByText("Jobs with no submittal")).toBeVisible();
    await expect(page.getByRole("heading", { name: "No job is waiting on a first submittal" })).toBeVisible();
    const funnel = page.getByRole("list", { name: "Funnel stages" });
    await expect(funnel.getByRole("listitem")).toHaveText([/^Matched\s*0/, /^Contacted\s*0/, /^Replied\s*0/, /^Screened\s*0/, /^Submitted\s*0/, /^Interview\s*0/, /^Start\s*0/]);
    await expect(page.getByText("No submittals went out in this range.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Response rate by channel" })).toBeVisible();

    // A range in the past: the dates are the page's state, so the URL carries them.
    await page.getByLabel("From", { exact: true }).fill("2020-01-01");
    await page.getByLabel("To", { exact: true }).fill("2020-01-31");
    await page.getByRole("button", { name: "Apply filters" }).click();
    await expect(page).toHaveURL(/from=2020-01-01&to=2020-01-31/);
    await expect(page.getByText("Jan 1 to Jan 31. Days are counted in UTC.")).toBeVisible();
    await expect(page.getByLabel("From", { exact: true })).toHaveValue("2020-01-01");

    // A range of more than a year is not sent on: the page falls back to the last 30 days.
    await page.goto("/analytics?from=2019-01-01&to=2020-06-01");
    await expect(page.getByRole("navigation", { name: "Date range presets" }).getByRole("link", { name: "Last 30 days" })).toHaveAttribute("aria-current", "page");

    const presets = page.getByRole("navigation", { name: "Date range presets" });
    await presets.getByRole("link", { name: "Last 7 days" }).click();
    await expect(page).toHaveURL(/from=\d{4}-\d{2}-\d{2}&to=\d{4}-\d{2}-\d{2}/);
    await expect(presets.getByRole("link", { name: "Last 7 days" })).toHaveAttribute("aria-current", "page");
    await presets.getByRole("link", { name: "Clear filters" }).click();
    await expect(page).toHaveURL(/\/analytics$/);

    // Every table has its CSV.
    for (const title of ["Funnel", "Time to submit", "Submittals per recruiter per week", "Response rate by channel", "Response rate by template", "Work done", "jobs with no submittal"]) {
      await expect(page.getByRole("link", { name: `Export ${title} as CSV` })).toHaveAttribute("href", /\/api\/v1\/analytics\/export\.csv\?.*view=agency/);
    }
    const download = page.waitForEvent("download");
    await page.getByRole("link", { name: "Export Funnel as CSV" }).click();
    expect((await download).suggestedFilename()).toMatch(/^analytics-agency-funnel-\d{4}-\d{2}-\d{2}-to-\d{4}-\d{2}-\d{2}\.csv$/);
  });

  test("a matched job shows in the funnel and in the recruiter's own view", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await importCandidates(page, CSV, 2);
    await newActiveJob(page);

    // Matching runs in the background: the funnel catches up within a few seconds.
    const matched = page.getByRole("list", { name: "Funnel stages" }).getByRole("listitem").first();
    await expect(async () => {
      await page.goto("/analytics");
      await expect(matched).toHaveText(/^Matched\s*2/);
    }).toPass({ timeout: 30_000 });
    await expect(page.getByRole("region", { name: "Headline numbers" }).getByText("Candidate and job pairs")).toBeVisible();

    // The owner's own view: the job is theirs, with two matches waiting for a decision.
    const view = page.getByRole("navigation", { name: "View" });
    await expect(view.getByRole("link", { name: "Agency" })).toHaveAttribute("aria-current", "page");
    await view.getByRole("link", { name: "My view" }).click();
    await expect(page).toHaveURL(/view=me/);
    await expect(page.getByRole("region", { name: "My numbers" })).toBeVisible();
    const jobs = page.getByRole("region", { name: "My jobs" });
    await expect(jobs.getByRole("link", { name: "Senior Java Developer" })).toBeVisible();
    const row = jobs.getByRole("row", { name: /Senior Java Developer/ });
    await expect(row.getByRole("cell").nth(3)).toHaveText("2"); // Matched
    await expect(page.getByRole("list", { name: "Matches to review" }).getByText("2 to review")).toBeVisible();
    await expect(page.getByText("Nothing is waiting for your approval.")).toBeVisible();
    await expect(page.getByRole("link", { name: "Export My jobs as CSV" })).toHaveAttribute("href", /table=my_jobs&view=me|view=me&table=my_jobs|table=my_jobs.*view=me/);

    // The job and client filters narrow the page; a job that isn't there shows nothing.
    await page.getByLabel("Job", { exact: true }).selectOption({ label: "Senior Java Developer" });
    await page.getByRole("button", { name: "Apply filters" }).click();
    await expect(page).toHaveURL(/job=[0-9a-f-]{36}/);
    await expect(jobs.getByRole("link", { name: "Senior Java Developer" })).toBeVisible();
  });

  test("a recruiter sees only their own view, a bench sales user is turned away", async ({ page, browser, baseURL }) => {
    await signUp(page, newOwnerAccount());

    const recruiter = await teammate(page, browser, baseURL, "recruiter");
    try {
      await sidebar(recruiter.page).getByRole("link", { name: "Analytics", exact: true }).click();
      await expect(recruiter.page.getByRole("region", { name: "My numbers" })).toBeVisible();
      await expect(recruiter.page.getByRole("navigation", { name: "View" })).toHaveCount(0);
      await expect(recruiter.page.getByLabel("Recruiter", { exact: true })).toHaveCount(0);
      // Asking for the agency's page or someone else's still lands on their own numbers.
      await recruiter.page.goto("/analytics?view=agency");
      await expect(recruiter.page.getByRole("region", { name: "My numbers" })).toBeVisible();
      await expect(recruiter.page.getByText("Riley Recruiter:")).toBeVisible();
    } finally {
      await recruiter.close();
    }

    const bench = await teammate(page, browser, baseURL, "bench_sales");
    try {
      await expect(sidebar(bench.page).getByRole("link", { name: "Analytics", exact: true })).toHaveCount(0);
      await bench.page.goto("/analytics");
      await expect(bench.page.getByRole("heading", { name: "Not available for your role" })).toBeVisible();
    } finally {
      await bench.close();
    }
  });

  test("the owner can open a recruiter's view from the agency page, and Recruitment off closes it", async ({ page, browser, baseURL }) => {
    await signUp(page, newOwnerAccount());
    const recruiter = await teammate(page, browser, baseURL, "recruiter");
    try {
      await page.goto("/analytics");
      const grid = page.getByRole("region", { name: "Submittals per recruiter per week" });
      await grid.getByRole("link", { name: "Riley Recruiter" }).click();
      await expect(page).toHaveURL(/view=me&recruiter=[0-9a-f-]{36}/);
      await expect(page.getByText("Riley Recruiter:")).toBeVisible();
      await expect(page.getByRole("region", { name: "My jobs" }).getByText("You don't own an open job.")).toBeVisible();
    } finally {
      await recruiter.close();
    }

    const response = await page.request.patch("/api/v1/agency/settings", { data: { recruitment_enabled: false } });
    expect(response.ok()).toBeTruthy();
    await page.goto("/analytics");
    await expect(page.getByRole("heading", { name: "Recruitment is turned off" })).toBeVisible();
    await expect(sidebar(page).getByRole("link", { name: "Analytics", exact: true })).toHaveCount(0);
  });
});
