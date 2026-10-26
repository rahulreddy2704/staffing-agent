import { expect, test, type Page } from "@playwright/test";

import { confirmVendor, newOwnerAccount, signUp } from "./helpers";

const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ravi,Kumar,ravi.kumar@example.com,(214) 555-0121,Java Developer,Dallas,TX,"Java, Spring Boot, Kafka"',
].join("\n");

const REQUIREMENT = `Subject: Senior Java Developer - Remote - C2C

Hi Partner,

Job Title: Senior Java Developer
Location: Remote
End Client: Harrowgate Financial Services
Tax Terms: C2C only

- Java 17, Spring Boot microservices and Kafka
- REST APIs, Oracle and MongoDB

Please share resumes to srikanth@rivulettech.example

Thanks & Regards,
Rivulet Tech Solutions
`;

async function benchConsultant(page: Page) {
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({ name: "bench.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  await page.getByRole("button", { name: "Import 1 row" }).click();
  await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
  await page.goto("/bench");
  await page.getByRole("button", { name: "Add consultants" }).click();
  const sheet = page.getByRole("dialog", { name: "Add consultants to the bench" });
  await sheet.getByRole("list", { name: "Candidates" }).getByLabel(/Ravi Kumar/).check();
  await sheet.getByRole("button", { name: "Add 1 to the bench" }).click();
  await expect(sheet).toBeHidden();
}

async function pasteRequirement(page: Page): Promise<string> {
  await page.goto("/requirements");
  await page.getByRole("button", { name: "Paste a requirement" }).click();
  const sheet = page.getByRole("dialog", { name: "Paste a vendor requirement" });
  await sheet.getByLabel("Requirement", { exact: true }).fill(REQUIREMENT);
  await sheet.getByRole("button", { name: "Add requirement" }).click();
  await expect(page).toHaveURL(/\/requirements\/[0-9a-f-]{36}$/);
  await confirmVendor(page);
  return page.url();
}

test.describe("bench matching and hotlists", () => {
  test("a requirement ranks the bench, and the consultant's hotlist lists the requirement", async ({ page }) => {
    // A new requirement refreshes the hotlists after a debounce of up to two minutes.
    test.setTimeout(240_000);
    await signUp(page, newOwnerAccount());
    await benchConsultant(page);
    const requirementUrl = await pasteRequirement(page);

    // Requirement -> consultants: the bench is matched on demand, with Apply instead of Contact now.
    const matches = page.getByRole("list", { name: "Matches" });
    // Reading the posting queues the bench's matching run on its own.
    await expect(matches.getByRole("link", { name: "Ravi Kumar" })).toBeVisible({ timeout: 30_000 });
    await expect(matches.getByRole("button", { name: "Apply Ravi Kumar" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Contact now" })).toHaveCount(0);

    // Consultant -> requirements: the new requirement already queued a refresh of the bench's
    // hotlists (it starts within two minutes); when none is pending, start one.
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Hotlists" }).click();
    await expect(page.getByRole("heading", { name: "Hotlists" })).toBeVisible();
    const refresh = page.getByRole("button", { name: "Refresh all hotlists" });
    if (await refresh.isEnabled()) await refresh.click();
    const top = page.getByRole("list", { name: "Top jobs for Ravi Kumar" });
    await expect(top.getByRole("link", { name: "Senior Java Developer" })).toBeVisible({ timeout: 180_000 });

    // One consultant's list: shortlist the job, then go apply from it.
    await page.getByRole("link", { name: "Ravi Kumar" }).click();
    await expect(page.getByRole("heading", { name: "Ravi Kumar" })).toBeVisible();
    const hotlist = page.getByRole("list", { name: "Hotlist" });
    const item = hotlist.getByRole("listitem", { name: /Senior Java Developer, score/ });
    const shortlisted = page.getByRole("group", { name: "Show jobs" }).getByRole("button", { name: /Shortlisted/ });
    await item.getByRole("button", { name: "Shortlist" }).click();
    // The view switch comes straight after the decision: the list must show the shortlisted job.
    await shortlisted.click();
    await expect(hotlist.getByRole("listitem", { name: /Senior Java Developer, score/ }).getByText("Shortlisted")).toBeVisible();

    await hotlist.getByRole("link", { name: "Apply to Senior Java Developer" }).click();
    await expect(page).toHaveURL(new RegExp(`^${requirementUrl}\\?apply=`));
    await expect(page.getByRole("dialog", { name: "Apply Ravi Kumar" })).toBeVisible();
  });
});
