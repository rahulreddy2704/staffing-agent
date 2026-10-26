import { expect, test, type Page } from "@playwright/test";

import { confirmVendor, newOwnerAccount, signUp } from "./helpers";

const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ravi,Kumar,ravi.kumar@example.com,(214) 555-0121,Java Developer,Dallas,TX,"Java, Spring Boot"',
].join("\n");

const REQUIREMENT = `Subject: Senior Java Developer - Remote - C2C

Hi Partner,

Job Title: Senior Java Developer
Location: Remote
End Client: Harrowgate Financial Services
Tax Terms: C2C only

- Java 17, Spring Boot microservices and Kafka

Please share resumes to srikanth@rivulettech.example

Thanks & Regards,
Rivulet Tech Solutions
`;

async function applyRavi(page: Page) {
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({ name: "bench.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  await page.getByRole("button", { name: "Import 1 row" }).click();
  await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
  await page.goto("/bench");
  await page.getByRole("button", { name: "Add consultants" }).click();
  const add = page.getByRole("dialog", { name: "Add consultants to the bench" });
  await add.getByRole("list", { name: "Candidates" }).getByLabel(/Ravi Kumar/).check();
  await add.getByRole("button", { name: "Add 1 to the bench" }).click();
  await expect(add).toBeHidden();

  await page.goto("/requirements");
  await page.getByRole("button", { name: "Paste a requirement" }).click();
  const paste = page.getByRole("dialog", { name: "Paste a vendor requirement" });
  await paste.getByLabel("Requirement", { exact: true }).fill(REQUIREMENT);
  await paste.getByRole("button", { name: "Add requirement" }).click();
  await expect(page).toHaveURL(/\/requirements\/[0-9a-f-]{36}$/);
  await confirmVendor(page);

  await page.getByRole("button", { name: "Apply a consultant" }).click();
  await page.getByRole("dialog", { name: "Apply a consultant" }).getByRole("button", { name: "Apply Ravi Kumar" }).click();
  const sheet = page.getByRole("dialog", { name: "Apply Ravi Kumar" });
  const checklist = sheet.getByRole("list", { name: "Verification checklist" });
  await expect(checklist).toBeVisible();
  await sheet.getByRole("button", { name: "Record consent" }).click();
  await expect(checklist.getByRole("listitem").filter({ hasText: "Consent and right to represent confirmed" }).getByLabel("Passed")).toBeVisible();
  const override = sheet.getByRole("form", { name: "Override failed checks" });
  if (await override.isVisible()) {
    await override.getByLabel(/Apply anyway/).fill("Fresh resume coming by email from the consultant.");
    await override.getByRole("button", { name: "Override failed checks" }).click();
    await expect(sheet.getByText(/^Overridden by/)).toBeVisible();
  }
  await sheet.getByRole("button", { name: "Continue to apply" }).click();
  await sheet.getByRole("button", { name: "Prepare application" }).click();
  await sheet.getByRole("group", { name: "Applied?" }).getByRole("button", { name: "Yes, applied" }).click();
  await expect(page.getByRole("dialog", { name: "Applied" })).toBeVisible();
}

test.describe("submission tracker and bench dashboard", () => {
  test("a submission moves across the board and shows on the dashboard", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await applyRavi(page);

    await page.goto("/submissions");
    await expect(page.getByRole("heading", { name: "Submissions", level: 1 })).toBeVisible();
    const applied = page.getByRole("list", { name: "Applied" });
    await expect(applied.getByRole("link", { name: "Ravi Kumar" })).toBeVisible();
    await applied.getByLabel("Move Ravi Kumar to").selectOption("interview");
    await expect(page.getByRole("list", { name: "Interview" }).getByRole("link", { name: "Ravi Kumar" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Export CSV" })).toHaveAttribute("href", /\/api\/v1\/submissions\/export\.csv/);

    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Bench dashboard" }).click();
    await expect(page.getByRole("heading", { name: "Bench dashboard" })).toBeVisible();
    const tiles = page.getByRole("region", { name: "Headline numbers" });
    await expect(tiles.getByText("1 of 1 reached interview")).toBeVisible();
    await expect(tiles.getByText("100%").first()).toBeVisible();
    await page.getByRole("navigation", { name: "Period" }).getByRole("link", { name: "30 days" }).click();
    await expect(page.getByText("The last 30 days. Days are counted in UTC.")).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("link", { name: "Export CSV" }).click();
    expect((await download).suggestedFilename()).toBe("bench-30-days.csv");
  });
});
