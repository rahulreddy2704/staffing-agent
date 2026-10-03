import { expect, test } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";
import { importCandidates, newActiveJob, recordTextConsent, setUpOutreach } from "./outreach-setup";

// Runs against the development stack: the console SMS backend (texts are logged, not sent),
// which turns on the Inbox's "Simulate an incoming text" form, and a Celery worker that sends
// queued messages and sorts replies (by AI with keys, by simple rules without).
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills,Desired Rate",
  'Ana,Silva,ana.silva@example.com,(214) 555-0111,Java Developer,Dallas,TX,"Java, Spring Boot, PostgreSQL, Kafka",$65/hr',
  'Ben,Okafor,ben.okafor@example.com,(214) 555-0112,Software Engineer,Plano,TX,"Java, React",',
].join("\n");

test.describe("outreach", () => {
  test("contact the top matches, get a text back in the Inbox and answer it", async ({ page }) => {
    // Matching, sending and sorting the reply each wait on the worker.
    test.slow();
    await signUp(page, newOwnerAccount());
    await setUpOutreach(page);
    await importCandidates(page, CSV, 2);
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
    // The row previews the latest message: her reply, or the pre-screen link (C5) sent after it.
    const row = threads.getByRole("link").filter({ hasText: "Ana Silva" });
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
