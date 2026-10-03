import { expect, test, type Page } from "@playwright/test";

import { newOwnerAccount, sidebar, signUp } from "./helpers";

const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ravi,Kumar,ravi.kumar@example.com,(214) 555-0121,Java Developer,Dallas,TX,"Java, Spring Boot"',
  'Mei,Chen,mei.chen@example.com,(214) 555-0122,Data Engineer,Austin,TX,"Python, Spark"',
  'Omar,Haddad,omar.haddad@example.com,(214) 555-0123,QA Engineer,Plano,TX,"Selenium, Java"',
].join("\n");

function isoDaysAgo(days: number): string {
  const now = new Date();
  const utc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()) - days * 24 * 60 * 60 * 1000;
  return new Date(utc).toISOString().slice(0, 10);
}

async function importCandidates(page: Page) {
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({ name: "bench.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  await page.getByRole("button", { name: "Import 3 rows" }).click();
  await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
}

test.describe("bench", () => {
  test("add consultants, update their status in bulk and edit their bench details", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await importCandidates(page);

    await sidebar(page).getByRole("link", { name: "Bench", exact: true }).click();
    await expect(page).toHaveURL(/\/bench$/);
    await expect(page.getByRole("heading", { name: "No one on the bench yet" })).toBeVisible();

    await page.getByRole("button", { name: "Add consultants" }).click();
    const sheet = page.getByRole("dialog", { name: "Add consultants to the bench" });
    const people = sheet.getByRole("list", { name: "Candidates" });
    await expect(people.getByRole("listitem")).toHaveCount(3);
    await people.getByLabel(/Ravi Kumar/).check();
    await people.getByLabel(/Mei Chen/).check();
    await sheet.getByRole("button", { name: "Add 2 to the bench" }).click();
    await expect(sheet).toBeHidden();

    const table = page.getByRole("table", { name: "Bench" });
    await expect(table.getByRole("link")).toHaveText(["Mei Chen", "Ravi Kumar"]);
    await expect(table.getByText("On bench", { exact: true })).toHaveCount(2);
    await expect(table.getByText("0 days", { exact: true })).toHaveCount(2);

    // Bulk: Ravi starts marketing.
    await table.getByLabel("Select Ravi Kumar").check();
    const bulk = page.getByRole("region", { name: "Bulk actions" });
    await bulk.getByLabel("Bench status").selectOption("marketing");
    await bulk.getByRole("button", { name: "Set status" }).click();
    await expect(page.getByRole("status").filter({ hasText: "1 updated" })).toBeVisible();
    const tabs = page.getByRole("navigation", { name: "Bench status" });
    await expect(tabs.getByRole("link", { name: /Marketing/ })).toContainText("1");
    await tabs.getByRole("link", { name: /Marketing/ }).click();
    await expect(page).toHaveURL(/status=marketing/);
    await expect(table.getByRole("link")).toHaveText(["Ravi Kumar"]);

    // His bench details, on his profile.
    await table.getByRole("link", { name: "Ravi Kumar" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Ravi Kumar" })).toBeVisible();
    const card = page.getByRole("region", { name: "Bench" });
    await card.getByRole("button", { name: "Edit" }).click();
    const form = card.getByRole("form", { name: "Edit bench details" });
    await form.getByLabel("On bench since").fill(isoDaysAgo(12));
    await form.getByLabel("Visa", { exact: true }).selectOption("stem_opt_ead");
    await form.getByLabel("Target rate from").fill("55");
    await form.getByLabel("Target rate to").fill("65");
    await form.getByLabel("C2C").check();
    await form.getByRole("button", { name: "Save bench details" }).click();
    await expect(card.getByText("12 days")).toBeVisible();
    await expect(card.getByText("STEM OPT EAD")).toBeVisible();
    await expect(card.getByText("$55–65/hr")).toBeVisible();
    await expect(page.getByText("Changed the bench status from on bench to marketing")).toBeVisible();

    await page.goto("/bench?visa=stem_opt_ead");
    await expect(table.getByRole("link")).toHaveText(["Ravi Kumar"]);
    await expect(table.getByText("12 days", { exact: true })).toBeVisible();
  });

  test("an owner can turn Bench Sales off and on", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await expect(sidebar(page).getByRole("link", { name: "Bench", exact: true })).toBeVisible();
    await page.goto("/settings/team");
    const card = page.getByRole("region", { name: "Bench Sales" });
    await card.getByRole("button", { name: "Turn off Bench Sales" }).click();
    await expect(card.getByText("Bench Sales is off")).toBeVisible();
    await expect(sidebar(page).getByRole("link", { name: "Bench", exact: true })).toBeHidden();
    await card.getByRole("button", { name: "Turn on Bench Sales" }).click();
    await expect(sidebar(page).getByRole("link", { name: "Bench", exact: true })).toBeVisible();
  });
});
