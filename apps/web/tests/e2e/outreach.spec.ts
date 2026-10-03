import { expect, test, type Page } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";

// Runs against the development stack: the console SMS backend (texts are logged, not sent),
// which turns on the Inbox's "Simulate an incoming text" form, and a Celery worker that sends
// queued messages and sorts replies (by AI with keys, by simple rules without).
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills,Desired Rate",
  'Ana,Silva,ana.silva@example.com,(214) 555-0111,Java Developer,Dallas,TX,"Java, Spring Boot, PostgreSQL, Kafka",$65/hr',
  'Ben,Okafor,ben.okafor@example.com,(214) 555-0112,Software Engineer,Plano,TX,"Java, React",',
].join("\n");

/** Texting numbers are unique across agencies, and every run signs up a new one. */
function textingNumber(): string {
  const exchange = 200 + Math.floor(Math.random() * 800);
  const line = String(Math.floor(Math.random() * 10_000)).padStart(4, "0");
  return `+1 512 ${exchange} ${line}`;
}

async function setUpOutreach(page: Page) {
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

async function importCandidates(page: Page) {
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({ name: "export.csv", mimeType: "text/csv", buffer: Buffer.from(CSV) });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByRole("heading", { name: "Import finished" })).toBeVisible();
}

/** A CSV import never records consent to texts; Ana gives it, so she's texted and Ben emailed. */
async function recordTextConsent(page: Page, name: string) {
  await page.goto("/candidates");
  await page.getByRole("table", { name: "Candidates" }).getByRole("link", { name }).click();
  const profile = page.getByRole("region", { name: "Profile" });
  await profile.getByRole("button", { name: "Edit" }).click();
  await page.getByRole("form", { name: "Edit candidate" }).getByLabel("Consented to text messages").check();
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(profile.getByText("Consented to text messages", { exact: true })).toBeVisible();
}

async function newActiveJob(page: Page): Promise<string> {
  await page.goto("/jobs/new");
  await page.getByRole("tab", { name: "Fill in a form" }).click();
  const form = page.getByRole("form", { name: "New job order" });
  await form.getByLabel("Job title").fill("Senior Java Developer");
  await form.getByLabel("Must-have skills").fill("Java");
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

test.describe("outreach", () => {
  test("contact the top matches, get a text back in the Inbox and answer it", async ({ page }) => {
    // Matching, sending and sorting the reply each wait on the worker.
    test.slow();
    await signUp(page, newOwnerAccount());
    await setUpOutreach(page);
    await importCandidates(page);
    await recordTextConsent(page, "Ana Silva");
    const jobUrl = await newActiveJob(page);

    // Contact top N: review the plan, then send it with one click.
    await page.getByRole("tab", { name: "Matches" }).click();
    const panel = page.getByRole("tabpanel", { name: "Matches" });
    const cards = panel.getByRole("list", { name: "Matches" }).getByRole("listitem").filter({ has: page.getByRole("link") });
    // Either ranker may put either first.
    await expect(cards).toHaveCount(2);
    await panel.getByRole("button", { name: "Contact top matches" }).click();
    const sheet = page.getByRole("dialog", { name: "Contact top matches" });
    await expect(sheet.getByLabel("How many")).toHaveValue("20");
    await sheet.getByRole("button", { name: "Review" }).click();
    const plan = sheet.getByRole("list", { name: "Who gets what" });
    // Ana's text may be held for quiet hours; it's a text either way.
    await expect(plan.getByRole("listitem").filter({ hasText: "Ana Silva" })).toContainText("Text");
    await expect(plan.getByRole("listitem").filter({ hasText: "Ben Okafor" })).toContainText("Email");
    await sheet.getByRole("button", { name: "Send to 2" }).click();
    await expect(sheet).toBeHidden();
    await expect(panel.getByText(/Queued 1 text and 1 email\./)).toBeVisible();

    // Ana texts back (faked with the development form).
    await page.goto("/inbox");
    await page.locator("summary", { hasText: "Simulate an incoming text" }).click();
    const simulate = page.getByRole("form", { name: "Simulate an incoming text" });
    await simulate.getByLabel("From number").fill("(214) 555-0111");
    await simulate.getByLabel("Their text").fill("Yes I'm interested");
    await simulate.getByRole("button", { name: "Receive it" }).click();
    await expect(simulate.getByText(/^Received\./)).toBeVisible();

    const threads = page.getByRole("list", { name: "Conversations", exact: true });
    const row = threads.getByRole("link").filter({ hasText: "Ana Silva" });
    await expect(row).toContainText("Yes I'm interested");
    await row.click();
    await expect(page).toHaveURL(/\/inbox\?thread=[0-9a-f-]{36}$/);

    const conversation = page.getByRole("region", { name: "Ana Silva" });
    const messages = conversation.getByRole("list", { name: "Messages" });
    const reply = messages.getByRole("article", { name: /^Ana Silva,/ });
    await expect(reply).toContainText("Yes I'm interested");
    // Sorting the reply runs in the background; the Inbox refreshes every 10 seconds.
    await expect(reply.getByText("Interested", { exact: true })).toBeVisible({ timeout: 60_000 });

    // Answer it. A reply to someone who just wrote isn't held for quiet hours.
    const composer = conversation.getByRole("form", { name: "Reply" });
    await composer.getByLabel("Text message").fill("Great! Does 3 pm today work for a quick call?");
    await composer.getByRole("button", { name: "Send" }).click();
    await expect(messages.getByRole("article", { name: /^Sent,/ }).filter({ hasText: "Does 3 pm today work" })).toBeVisible();
    await expect(composer.getByLabel("Text message")).toHaveValue("");

    // The job's Outreach tab sums it up.
    await page.goto(jobUrl);
    await page.getByRole("tab", { name: "Outreach" }).click();
    const contacted = page.getByRole("table", { name: "Candidates contacted" });
    await expect(contacted.getByRole("row").filter({ hasText: "Ana Silva" })).toContainText("Interested");
    await expect(contacted.getByRole("row").filter({ hasText: "Ben Okafor" })).toContainText("Email");
  });
});
