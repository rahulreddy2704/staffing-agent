import { expect, test, type Page } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";

// Works with or without AI keys: without them (as in CI) matches are ranked by rules and the run
// says why; with them the AI ranks. The skill chips and the filters don't depend on the ranker.
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills,Desired Rate",
  'Ana,Silva,ana.silva@example.com,(214) 555-0111,Java Developer,Dallas,TX,"Java, Spring Boot, PostgreSQL, Kafka",$65/hr',
  'Ben,Okafor,ben.okafor@example.com,(214) 555-0112,Software Engineer,Plano,TX,"Java, React",',
  'Cy,Tan,cy.tan@example.com,(303) 555-0113,Java Developer,Denver,CO,"Java, Spring Boot, PostgreSQL",',
  'Dee,Ray,dee.ray@example.com,(214) 555-0114,Registered Nurse,Dallas,TX,"BLS, ACLS",',
].join("\n");

async function importCandidates(page: Page) {
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({ name: "export.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  await page.getByRole("button", { name: "Import 4 rows" }).click();
  await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
}

async function newActiveJob(page: Page) {
  await page.goto("/jobs/new");
  await page.getByRole("tab", { name: "Fill in a form" }).click();
  const form = page.getByRole("form", { name: "New job order" });
  await form.getByLabel("Job title").fill("Senior Java Developer");
  await form.getByLabel("Must-have skills").fill("Java, Spring Boot, PostgreSQL");
  await form.getByLabel("Nice-to-have skills").fill("Kafka");
  await form.getByLabel("Minimum years of experience").fill("5");
  await form.getByLabel("Work arrangement").selectOption("hybrid");
  await form.getByLabel("City").fill("Dallas");
  await form.getByLabel("State").fill("TX");
  await form.getByLabel("Pay up to").fill("70");
  await form.getByRole("button", { name: "Save job order" }).click();
  await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
  await page.getByRole("button", { name: "Activate job" }).click();
  await expect(page.getByText("Active", { exact: true })).toBeVisible();
}

test.describe("matching", () => {
  test("activating a job ranks candidates; shortlist, reject and contact them", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await importCandidates(page);
    await newActiveJob(page);

    await page.getByRole("tab", { name: "Matches" }).click();
    const panel = page.getByRole("tabpanel", { name: "Matches" });
    await expect(panel.getByText("Ranked 2 of 3 eligible candidates")).toBeVisible();
    const ranker = panel.getByText(/^Ranked by (AI|rules)$/);
    await expect(ranker).toBeVisible();
    const byRules = (await ranker.textContent()) === "Ranked by rules";
    // A rules ranking always says why the AI didn't rank (no key, or the AI failed).
    if (byRules) await expect(panel.getByText(/ranked by rules\./)).toBeVisible();
    await expect(panel.getByText("Left out: 1 outside the job's area.")).toBeVisible();

    const list = panel.getByRole("list", { name: "Matches" });
    const cards = list.getByRole("listitem").filter({ has: page.getByRole("link") });
    await expect(cards.getByRole("link")).toHaveText(["Ana Silva", "Ben Okafor"]);
    const ana = cards.filter({ hasText: "Ana Silva" });
    const ben = cards.filter({ hasText: "Ben Okafor" });
    if (byRules) {
      await expect(ana.getByText("Has all 3 must-haves")).toBeVisible();
      await expect(ben.getByText("1 of 3 must-haves (missing Spring Boot and PostgreSQL)")).toBeVisible();
    }
    await expect(ben.getByRole("list", { name: "Skill coverage" }).getByRole("listitem")).toHaveCount(4);

    await ana.getByRole("button", { name: "Shortlist" }).click();
    await expect(ana.getByText("Shortlisted", { exact: true })).toBeVisible();

    await ben.getByRole("button", { name: "Not a fit" }).click();
    const reject = page.getByRole("form", { name: "Reject candidate" });
    await reject.getByLabel("Reason").selectOption("missing_skills");
    await reject.getByRole("button", { name: "Reject" }).click();
    await expect(reject).toBeHidden();
    await expect(cards.getByRole("link")).toHaveText(["Ana Silva"]);
    await panel.getByRole("button", { name: /^Rejected/ }).click();
    await expect(panel.getByText("Missing required skills")).toBeVisible();

    await panel.getByRole("button", { name: /^Shortlisted/ }).click();
    await cards.filter({ hasText: "Ana Silva" }).getByRole("button", { name: "Contact now" }).click();
    const contact = page.getByRole("dialog", { name: "Contact Ana Silva" });
    await expect(contact.getByRole("link", { name: "(214) 555-0111" })).toHaveAttribute("href", "tel:+12145550111");
    // No SMS consent from a CSV import, so texting is off.
    await expect(contact.getByRole("button", { name: "I texted them" })).toBeDisabled();
    await contact.getByRole("button", { name: "I called them" }).click();
    await expect(contact).toBeHidden();
    await panel.getByRole("button", { name: /^Contacted/ }).click();
    await expect(panel.getByText("Contacted by phone")).toBeVisible();

    // A re-run keeps the decisions.
    await panel.getByRole("button", { name: /^Ranked/ }).click();
    await panel.getByRole("button", { name: "Re-run matching" }).click();
    await expect(panel.getByText("Ranked 2 of 3 eligible candidates")).toBeVisible();
    await expect(cards.getByRole("link")).toHaveText(["Ana Silva"]);
    await expect(cards.filter({ hasText: "Ana Silva" }).getByText("Contacted", { exact: true })).toBeVisible();

    // The candidate's timeline records the contact.
    await cards.getByRole("link", { name: "Ana Silva" }).click();
    await expect(page).toHaveURL(/\/candidates\/[0-9a-f-]{36}$/);
    await expect(page.getByText("Contacted by phone about Senior Java Developer")).toBeVisible();
  });

  test("a draft job asks to be activated first", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await page.goto("/jobs/new");
    await page.getByRole("tab", { name: "Fill in a form" }).click();
    await page.getByRole("form", { name: "New job order" }).getByLabel("Job title").fill("Forklift Operator");
    await page.getByRole("button", { name: "Save job order" }).click();
    await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
    await page.getByRole("tab", { name: "Matches" }).click();
    await expect(page.getByText("Activate the job to match candidates.")).toBeVisible();
  });
});
