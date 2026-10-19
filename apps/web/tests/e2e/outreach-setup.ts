import { expect, type Page } from "@playwright/test";

// Setting up an agency to text candidates about an active job (outreach and pre-screen specs).

/** Texting numbers are unique across agencies, and every run signs up a new one. */
function textingNumber(): string {
  const exchange = 200 + Math.floor(Math.random() * 800);
  const line = String(Math.floor(Math.random() * 10_000)).padStart(4, "0");
  return `+1 512 ${exchange} ${line}`;
}

export async function setUpOutreach(page: Page) {
  await page.goto("/settings/outreach");
  const form = page.getByRole("form", { name: "Outreach settings" });
  await form.getByLabel("Texting number").fill(textingNumber());
  await form.getByLabel("Postal address").fill("100 Congress Ave, Suite 200, Austin, TX 78701");
  await form.getByRole("button", { name: "Save settings" }).click();
  await expect(form.getByText("Saved.")).toBeVisible();
  const readiness = page.getByRole("list", { name: "Readiness" });
  await expect(readiness.getByText(/Texting ready\./)).toBeVisible();
  await expect(readiness.getByText(/Email ready\./)).toBeVisible();
}

export async function importCandidates(page: Page, csv: string, rows: number) {
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({ name: "export.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  await page.getByRole("button", { name: `Import ${rows} ${rows === 1 ? "row" : "rows"}` }).click();
  await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
}

/** A CSV import never records consent to texts; Ana gives it, so she's texted and Ben emailed. */
export async function recordTextConsent(page: Page, name: string) {
  await page.goto("/candidates");
  await page.getByRole("table", { name: "Candidates" }).getByRole("link", { name }).click();
  const profile = page.getByRole("region", { name: "Profile" });
  await profile.getByRole("button", { name: "Edit" }).click();
  await page.getByRole("form", { name: "Edit candidate" }).getByLabel("Consented to text messages").check();
  await page.getByRole("button", { name: "Save changes" }).click();
  // The line now reads "Consented to text messages (<source>, <date>)", so match the phrase up to the bracket.
  await expect(profile.getByText(/^Consented to text messages \(/)).toBeVisible();
}

export async function newActiveJob(page: Page, mustHave = "Java"): Promise<string> {
  await page.goto("/jobs/new");
  await page.getByRole("tab", { name: "Fill in a form" }).click();
  const form = page.getByRole("form", { name: "New job order" });
  await form.getByLabel("Job title").fill("Senior Java Developer");
  await form.getByLabel("Must-have skills").fill(mustHave);
  await form.getByLabel("Work arrangement").selectOption("hybrid");
  await form.getByLabel("City").fill("Dallas");
  await form.getByLabel("State").fill("TX");
  await form.getByLabel("Pay up to").fill("70");
  await form.getByRole("button", { name: "Save job order" }).click();
  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
  await page.getByRole("button", { name: "Activate job" }).click();
  await expect(page.getByText("Active", { exact: true })).toBeVisible();
  return page.url();
}
