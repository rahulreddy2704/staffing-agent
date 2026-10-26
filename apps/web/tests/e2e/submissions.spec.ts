import { expect, test, type Locator, type Page } from "@playwright/test";

import { confirmVendor, newOwnerAccount, signUp } from "./helpers";

const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ravi,Kumar,ravi.kumar@example.com,(214) 555-0121,Java Developer,Dallas,TX,"Java, Spring Boot"',
].join("\n");

function requirementText(vendor: string, contact: string, title: string): string {
  return `Subject: ${title} - Charlotte, NC - C2C

Hi Partner,

Job Title: ${title}
Location: Charlotte, NC (Hybrid)
End Client: Harrowgate Financial Services
Tax Terms: C2C only

- Java 17, Spring Boot microservices and Kafka
- REST APIs, Oracle and MongoDB

Please share resumes to ${contact}

Thanks & Regards,
${vendor}
`;
}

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

async function pasteRequirement(page: Page, text: string) {
  await page.goto("/requirements");
  await page.getByRole("button", { name: "Paste a requirement" }).click();
  const sheet = page.getByRole("dialog", { name: "Paste a vendor requirement" });
  await sheet.getByLabel("Requirement", { exact: true }).fill(text);
  await sheet.getByRole("button", { name: "Add requirement" }).click();
  await expect(page).toHaveURL(/\/requirements\/[0-9a-f-]{36}$/);
  await confirmVendor(page);
}

/** Step 1 (BS4): record consent, override what still fails (with a reason), continue. */
async function prepare(sheet: Locator) {
  const checklist = sheet.getByRole("list", { name: "Verification checklist" });
  await expect(checklist).toBeVisible();
  await sheet.getByRole("form", { name: "Record consent" }).getByRole("button", { name: "Record consent" }).click();
  await expect(checklist.getByRole("listitem").filter({ hasText: "Consent and right to represent confirmed" }).getByLabel("Passed")).toBeVisible();
  const override = sheet.getByRole("form", { name: "Override failed checks" });
  if (await override.isVisible()) {
    await override.getByLabel(/Apply anyway/).fill("Consultant confirmed relocation and sent a fresh resume by email.");
    await override.getByRole("button", { name: "Override failed checks" }).click();
    await expect(sheet.getByText(/^Overridden by Olivia Owner/)).toBeVisible();
  }
  await sheet.getByRole("button", { name: "Continue to apply" }).click();
}

async function startApply(page: Page) {
  await page.getByRole("button", { name: "Apply a consultant" }).click();
  const picker = page.getByRole("dialog", { name: "Apply a consultant" });
  await picker.getByRole("button", { name: "Apply Ravi Kumar" }).click();
  const sheet = page.getByRole("dialog", { name: "Apply Ravi Kumar" });
  await prepare(sheet);
  await expect(sheet.getByLabel("End client")).toHaveValue("Harrowgate Financial Services");
  return sheet;
}

test.describe("applying consultants", () => {
  test("apply a bench consultant, confirm it went out, and be stopped from a second vendor", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await benchConsultant(page);
    await pasteRequirement(page, requirementText("Rivulet Tech Solutions", "srikanth@rivulettech.example", "Senior Java Developer"));

    const submissions = page.getByRole("list", { name: "Submissions" });
    await expect(page.getByText("No one applied yet.")).toBeVisible();
    const sheet = await startApply(page);
    await expect(sheet.getByLabel("Vendor contact email")).toHaveValue("srikanth@rivulettech.example");
    await sheet.getByLabel("Rate submitted").fill("65");
    // The consent recorded in the checklist carries over.
    await expect(sheet.getByLabel(/right to represent/)).toBeChecked();
    await sheet.getByRole("button", { name: "Prepare application" }).click();

    // An email requirement: without a connected mailbox, the recruiter emails as usual and confirms.
    await expect(sheet.getByRole("link", { name: "Connect your mailbox" })).toBeVisible();
    await sheet.getByRole("group", { name: "Applied?" }).getByRole("button", { name: "Yes, applied" }).click();
    const done = page.getByRole("dialog", { name: "Applied" });
    await expect(done.getByText("Submitted for Harrowgate Financial Services.")).toBeVisible();
    await done.getByRole("button", { name: "Close" }).first().click();

    await expect(submissions.getByText("Applied", { exact: true })).toBeVisible();
    await expect(submissions.getByText(/Applied on the site by Olivia Owner/)).toBeVisible();
    await expect(submissions.getByText(/\$65\/hr/)).toBeVisible();

    // The same end client, posted by another vendor: blocked (rule 18).
    await pasteRequirement(page, requirementText("Nimbus Staffing", "kavya@nimbus.example", "Java Microservices Lead"));
    const second = await startApply(page);
    await second.getByRole("button", { name: "Prepare application" }).click();
    await expect(second.getByRole("alert")).toContainText("Ravi Kumar was already submitted to Harrowgate Financial Services");
  });

  test("mailbox and Chrome extension settings", async ({ page }) => {
    await signUp(page, newOwnerAccount());

    await page.goto("/settings/mailbox");
    await expect(page.getByRole("heading", { name: "Mailbox" })).toBeVisible();
    await page.getByLabel("Provider").selectOption("custom");
    await page.getByLabel("SMTP server").fill("smtp.invalid");
    await page.getByLabel("Password").fill("not-a-real-password");
    await page.getByRole("button", { name: "Connect mailbox" }).click();
    await expect(page.getByRole("form", { name: "Mailbox settings" }).getByRole("alert")).toContainText("Couldn't find the mail server 'smtp.invalid'.");

    await page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: "Chrome extension" }).click();
    await expect(page.getByRole("heading", { name: "Chrome extension" })).toBeVisible();
    await expect(page.getByText("None yet.")).toBeVisible();
    await page.getByRole("button", { name: "Create a token" }).click();
    await expect(page.getByLabel("Extension token", { exact: true })).toHaveText(/^spx_/);
    const tokens = page.getByRole("list", { name: "Extension tokens" });
    await expect(tokens.getByText("Pasted into the extension")).toBeVisible();
    await tokens.getByRole("button", { name: "Revoke Pasted into the extension" }).click();
    await expect(page.getByText("None yet.")).toBeVisible();
  });
});
