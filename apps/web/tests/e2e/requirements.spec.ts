import { readFileSync } from "node:fs";
import path from "node:path";

import { expect, test, type Page } from "@playwright/test";

import { newOwnerAccount, sidebar, signUp } from "./helpers";

// The API's labelled fixtures: one role posted by three vendors, and a W2-only posting.
const FIXTURES = path.resolve(__dirname, "../../../api/tests/fixtures/requirements");
const fixture = (name: string) => readFileSync(path.join(FIXTURES, name), "utf-8");

const C2C_ROLE = `Subject: Salesforce Developer - Remote - C2C

Hi Partner,

Job Title: Salesforce Developer
Location: Remote
End Client: Juniper Lane Retail
Tax Terms: C2C only
Visa: USC/GC. No H1B.

- Apex, Lightning Web Components and Flows
- Integrations with REST APIs and MuleSoft
- Sales Cloud and Service Cloud configuration

Please share resumes to maya@quillstone.example

Thanks & Regards,
Maya Patel
Quillstone Consulting LLC
`;

async function pasteRequirement(page: Page, text: string) {
  await page.goto("/requirements");
  await page.getByRole("button", { name: "Paste a requirement" }).click();
  const sheet = page.getByRole("dialog", { name: "Paste a vendor requirement" });
  await sheet.getByLabel("Requirement", { exact: true }).fill(text);
  await sheet.getByRole("button", { name: "Add requirement" }).click();
  await expect(page).toHaveURL(/\/requirements\/[0-9a-f-]{36}$/);
}

test.describe("requirements", () => {
  test("paste requirements, read their terms, and see one card per role in the C2C feed", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await sidebar(page).getByRole("link", { name: "Requirements" }).click();
    await expect(page).toHaveURL(/\/requirements$/);
    await expect(page.getByRole("heading", { name: "No C2C requirements yet" })).toBeVisible();

    // A C2C requirement: the terms are read at once, with the clause each came from.
    await pasteRequirement(page, C2C_ROLE);
    await expect(page.getByRole("heading", { name: "Salesforce Developer" })).toBeVisible();
    const terms = page.getByRole("region", { name: "Terms" }).or(page.locator("div", { has: page.getByText("Tax terms") }).first());
    await expect(terms.getByText("C2C", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("Green card, US citizen only")).toBeVisible();
    await expect(page.getByText("Remote", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("H-1B", { exact: true })).toBeVisible();
    const evidence = page.getByRole("list", { name: "Where the terms come from" });
    await expect(evidence).toContainText("Tax Terms: C2C only");
    await expect(page.getByRole("link", { name: /maya@quillstone\.example/ })).toBeVisible();
    await expect(page.getByText("Quillstone Consulting LLC").first()).toBeVisible();

    // The Back chevron sits left of the title on a detail page, and returns to the list.
    await page.getByRole("button", { name: "Back" }).click();
    await expect(page).toHaveURL(/\/requirements$/);
    await expect(page.getByRole("button", { name: "Back" })).toHaveCount(0);

    // The same role from three vendors, and a W2-only role.
    for (const name of ["dedupe/d01a.txt", "dedupe/d01b.txt", "dedupe/d01c.txt", "r03.txt"]) {
      await pasteRequirement(page, fixture(name));
    }
    await expect(page.getByText("No other vendor has posted this role.")).toBeVisible(); // r03

    await sidebar(page).getByRole("link", { name: "Requirements" }).click();
    const cards = page.getByRole("article");
    await expect(cards).toHaveCount(2); // the Salesforce role and the Java role; W2 only is hidden
    const java = cards.filter({ hasText: "3 vendors" });
    await expect(java).toHaveCount(1);
    await expect(java.getByRole("list", { name: "Posted by" }).getByRole("listitem")).toHaveCount(3);
    await expect(page.getByText("Python Developer")).toHaveCount(0);

    await page.getByRole("navigation", { name: "Tax terms" }).getByRole("link", { name: "All tax terms" }).click();
    await expect(page).toHaveURL(/c2c=all/);
    await expect(cards).toHaveCount(3);
    const python = cards.filter({ hasText: "Python Developer" });
    await expect(python.getByText("No C2C", { exact: true })).toBeVisible();

    // A recruiter corrects the W2 role: it moves into the C2C feed.
    await python.getByRole("link", { name: "Python Developer" }).first().click();
    await page.getByRole("button", { name: "Correct" }).click();
    await page.getByLabel("Corp-to-corp").selectOption("yes");
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("(edited)").first()).toBeVisible();

    // Taking one copy out of the Java group.
    await sidebar(page).getByRole("link", { name: "Requirements" }).click();
    await expect(cards).toHaveCount(3);
    await java.getByRole("list", { name: "Posted by" }).getByRole("link").nth(1).click();
    await page.getByRole("button", { name: "Not the same role" }).click();
    await expect(page.getByText("No other vendor has posted this role.")).toBeVisible();
    await sidebar(page).getByRole("link", { name: "Requirements" }).click();
    await expect(cards).toHaveCount(4);

    // Filters live in the URL.
    await page.getByLabel("Skills").fill("Apex");
    await page.getByRole("button", { name: "Apply filters" }).click();
    await expect(page).toHaveURL(/skills=Apex/);
  });
});
