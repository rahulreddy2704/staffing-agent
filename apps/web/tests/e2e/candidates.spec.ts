import path from "node:path";

import { expect, test } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";

// Tasks run inline in the e2e stack (CELERY_TASK_ALWAYS_EAGER), so imports finish before the
// page polls. Neither flow needs an AI key: CSV rows aren't parsed by the LLM, and a scanned
// PDF fails before any LLM call.
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills,Visa Status",
  'Maria,Garcia,maria.garcia@example.com,(214) 555-0101,Registered Nurse,Dallas,TX,"BLS, ACLS",US Citizen',
  'Wei,Zhang,wei.zhang@example.com,214-555-0102,Data Engineer,Austin,TX,"Python, SQL",H-1B',
  "Maria,Garcia,MARIA.GARCIA@example.com,,Charge Nurse,Dallas,TX,Telemetry,",
].join("\n");

const SCANNED_PDF = path.resolve(__dirname, "../../../api/tests/fixtures/resumes/no_text.pdf");

test.describe("candidates", () => {
  test("import a CSV, find a candidate, and edit their profile", async ({ page }) => {
    await signUp(page, newOwnerAccount());

    await page.goto("/candidates");
    await expect(page.getByRole("heading", { name: "No candidates yet" })).toBeVisible();
    await page.getByRole("link", { name: "Add candidates" }).click();

    await page.getByRole("tab", { name: "Import a CSV" }).click();
    await page.getByLabel("CSV export from your ATS").setInputFiles({
      name: "bullhorn-export.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(CSV),
    });
    await page.getByRole("button", { name: "Continue to column mapping" }).click();

    // The mapping is suggested from the headers.
    await expect(page.getByRole("heading", { name: "Match columns to candidate fields" })).toBeVisible();
    await expect(page.getByLabel("Mobile Phone")).toHaveValue("phone");
    await expect(page.getByLabel("Visa Status")).toHaveValue("work_authorization");
    await page.getByRole("button", { name: "Import 3 rows" }).click();

    await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
    // The third row is Maria again: merged, not created twice.
    await expect(page.getByText("2 new · 1 merged")).toBeVisible();
    await page.getByRole("link", { name: "View candidates" }).click();

    const table = page.getByRole("table", { name: "Candidates" });
    await expect(table.getByRole("link")).toHaveCount(2);

    await page.getByLabel("Keywords").fill("nurses");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page).toHaveURL(/q=nurses/);
    await expect(table.getByRole("link")).toHaveText(["Maria Garcia"]);

    await page.goto("/candidates?skills=python&work_authorization=h1b");
    await expect(table.getByRole("link")).toHaveText(["Wei Zhang"]);
    await page.goto("/candidates?location=Dallas%2C%20TX");
    // Next.js 15.5 can drop a <Link> click made during hydration (vercel/next.js#98305).
    await page.waitForLoadState("networkidle");
    await table.getByRole("link", { name: "Maria Garcia" }).click();

    await expect(page.getByRole("heading", { level: 1, name: "Maria Garcia" })).toBeVisible();
    const profile = page.getByRole("region", { name: "Profile" });
    await expect(profile.getByText("maria.garcia@example.com")).toBeVisible();
    await expect(profile.getByText("BLS")).toBeVisible();
    await expect(profile.getByText("Telemetry")).toBeVisible();

    await profile.getByRole("button", { name: "Edit" }).click();
    await page.getByLabel("Title").fill("ICU Charge Nurse");
    await page.getByLabel("Availability").fill("2 weeks notice");
    await page.getByRole("button", { name: "Save changes" }).click();

    await expect(profile.getByText("2 weeks notice")).toBeVisible();
    // The timeline is rendered on the server; reload rather than rely on router.refresh(),
    // which Next.js 15.5 sometimes drops (vercel/next.js#98305).
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: "Maria Garcia" })).toBeVisible();
    const activity = page.getByRole("region", { name: "Activity" });
    await expect(activity.getByText("Edited availability and title")).toBeVisible();
    await expect(activity.getByText(/Updated from a CSV import \(same email\)/)).toBeVisible();
  });

  test("a resume that can't be read shows why and can be retried", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await page.goto("/candidates/import");

    await page.getByRole("tabpanel", { name: "Upload resumes" }).locator('input[type="file"]').setInputFiles(SCANNED_PDF);
    await expect(page.getByRole("list", { name: "Files to upload" })).toContainText("no_text.pdf");
    await page.getByRole("button", { name: "Upload 1 resume" }).click();

    await expect(page).toHaveURL(/\/candidates\/imports\//);
    await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
    const files = page.getByRole("table", { name: "Uploaded files" });
    await expect(files.getByText("Failed", { exact: true })).toBeVisible();
    await expect(files.getByText(/scanned image; OCR isn't supported yet/)).toBeVisible();
    await expect(files.getByRole("button", { name: "Retry parsing no_text.pdf" })).toBeVisible();

    await page.goto("/candidates");
    await expect(page.getByText("1 resume couldn't be parsed.")).toBeVisible();
    await page.getByRole("link", { name: "Review and retry" }).click();
    const attention = page.getByRole("region", { name: "Needs attention" });
    await expect(attention.getByText("no_text.pdf")).toBeVisible();
    await attention.getByRole("button", { name: "Retry parsing no_text.pdf" }).click();
    // Retrying a scanned PDF fails again, with the same explanation.
    await expect(attention.getByText(/scanned image/)).toBeVisible();
  });
});
