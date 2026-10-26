import { expect, test, type Page } from "@playwright/test";

import { confirmVendor, logIn, newOwnerAccount, signUp, uniqueId } from "./helpers";

const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ravi,Kumar,ravi.kumar@example.com,(214) 555-0121,Java Developer,Dallas,TX,"Java, Spring Boot"',
].join("\n");

const CHECKS = [
  "Visa allowed for this role",
  "C2C / tax terms allowed",
  "Rate within both ranges",
  "Location, relocation or remote fits",
  "Not already submitted to this end client",
  "Resume updated recently",
  "Consent and right to represent confirmed",
  "Must-have skills covered",
  "Requirement still open",
];

function requirementText(title: string): string {
  return `Subject: ${title} - Charlotte, NC - C2C

Hi Partner,

Job Title: ${title}
Location: Charlotte, NC (Hybrid)
End Client: Harrowgate Financial Services
Tax Terms: C2C only

- Java 17, Spring Boot microservices and Kafka
- REST APIs, Oracle and MongoDB

Please share resumes to srikanth@rivulettech.example

Thanks & Regards,
Rivulet Tech Solutions
`;
}

async function pasteRequirement(page: Page, title: string) {
  await page.goto("/requirements");
  await page.getByRole("button", { name: "Paste a requirement" }).click();
  const sheet = page.getByRole("dialog", { name: "Paste a vendor requirement" });
  await sheet.getByLabel("Requirement", { exact: true }).fill(requirementText(title));
  await sheet.getByRole("button", { name: "Add requirement" }).click();
  await expect(page).toHaveURL(/\/requirements\/[0-9a-f-]{36}$/);
  await confirmVendor(page);
}

async function openApply(page: Page, name: string) {
  await page.getByRole("button", { name: "Apply a consultant" }).click();
  const picker = page.getByRole("dialog", { name: "Apply a consultant" });
  if (name !== "Ravi Kumar") await picker.getByLabel("Search the bench").fill(name);
  await picker.getByRole("button", { name: `Apply ${name}` }).click();
  return page.getByRole("dialog", { name: `Apply ${name}` });
}

test.describe("prepare and verify", () => {
  test("the checklist explains every check, consent is recorded and an override needs a reason", async ({ page }) => {
    await signUp(page, newOwnerAccount());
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
    await pasteRequirement(page, "Senior Java Developer");

    const sheet = await openApply(page, "Ravi Kumar");
    const checklist = sheet.getByRole("list", { name: "Verification checklist" });
    await expect(checklist.getByRole("listitem")).toHaveCount(CHECKS.length);
    for (const label of CHECKS) await expect(checklist.getByText(label, { exact: true })).toBeVisible();
    // A failed check says why: Dallas is not Charlotte, and there's no resume on file.
    await expect(checklist.getByText(/Based in Dallas, TX; the job is hybrid in Charlotte, NC/)).toBeVisible();
    await expect(sheet.getByText("No parsed resume on file, so there's nothing to tailor.", { exact: false })).toBeVisible();
    await expect(sheet.getByRole("button", { name: "Continue to apply" })).toBeDisabled();

    await sheet.getByLabel("How the consultant agreed").selectOption("phone");
    await sheet.getByRole("button", { name: "Record consent" }).click();
    await expect(sheet.getByText(/^By phone, recorded by Olivia Owner/)).toBeVisible();
    await expect(checklist.getByRole("listitem").filter({ hasText: "Consent and right to represent confirmed" }).getByLabel("Passed")).toBeVisible();

    const override = sheet.getByRole("form", { name: "Override failed checks" });
    await expect(override.getByRole("button", { name: "Override failed checks" })).toBeDisabled();
    await override.getByLabel(/Apply anyway/).fill("Consultant relocates to Charlotte; fresh resume coming by email.");
    await override.getByRole("button", { name: "Override failed checks" }).click();
    await expect(sheet.getByText(/^Overridden by Olivia Owner.*Consultant relocates to Charlotte/)).toBeVisible();
    await expect(sheet.getByText("Passed with an override")).toBeVisible();
    await sheet.getByRole("button", { name: "Continue to apply" }).click();
    await expect(sheet.getByLabel("End client")).toHaveValue("Harrowgate Financial Services");
    await expect(sheet.getByLabel(/right to represent/)).toBeChecked();
  });

  test("a seeded consultant's resume is tailored beside the base, approved and downloaded", async ({ page }) => {
    // Needs `make seed`: demo consultants have parsed resumes. Without it there's nothing to tailor.
    await logIn(page, "owner@demo.staffpilot.dev", "staffpilot-demo");
    const seeded = await page
      .waitForURL(/\/dashboard/, { timeout: 15_000 })
      .then(() => true)
      .catch(() => false);
    test.skip(!seeded, "the demo agency isn't seeded (run make seed)");

    await pasteRequirement(page, `Java Developer ${uniqueId()}`);
    await page.getByRole("button", { name: "Apply a consultant" }).click();
    const picker = page.getByRole("dialog", { name: "Apply a consultant" });
    const first = picker.getByRole("list", { name: "Bench consultants" }).getByRole("button", { name: /^Apply / }).first();
    const label = (await first.getAttribute("aria-label")) ?? "";
    await first.click();
    const sheet = page.getByRole("dialog", { name: label });

    await expect(sheet.getByText(/Reordered only|Reworded by AI/)).toBeVisible({ timeout: 30_000 });
    await expect(sheet.getByRole("region", { name: "Summary" }).getByText("Base resume")).toBeVisible();
    await expect(sheet.getByRole("region", { name: "Skills" })).toBeVisible();
    await sheet.getByRole("button", { name: "Approve tailored resume" }).click();
    await expect(sheet.getByText(/^Approved by/)).toBeVisible();
    await expect(sheet.getByText("The approved tailored resume goes out.")).toBeVisible();

    const download = page.waitForEvent("download");
    await sheet.getByRole("button", { name: "Word" }).click();
    expect((await download).suggestedFilename()).toMatch(/\.docx$/);
  });
});
