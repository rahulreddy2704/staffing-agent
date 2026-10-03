import { expect, test, type Page } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";
import { importCandidates, newActiveJob, recordTextConsent, setUpOutreach } from "./outreach-setup";

// Runs against the development stack (console SMS backend, a worker or eager tasks): a reply
// sorted as interested sends the pre-screen link, the candidate takes it on a phone, and the
// result reaches the job's Matches tab.
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills,Desired Rate",
  'Ana,Silva,ana.silva@example.com,(214) 555-0111,Java Developer,Dallas,TX,"Java, Spring Boot, PostgreSQL",$65/hr',
].join("\n");
const PHONE = { width: 390, height: 844 };

async function contactAna(page: Page) {
  await page.getByRole("tab", { name: "Matches" }).click();
  const panel = page.getByRole("tabpanel", { name: "Matches" });
  await expect(panel.getByRole("list", { name: "Matches" }).getByRole("listitem").filter({ hasText: "Ana Silva" })).toHaveCount(1);
  await panel.getByRole("button", { name: "Contact top matches" }).click();
  const sheet = page.getByRole("dialog", { name: "Contact top matches" });
  await sheet.getByRole("button", { name: "Review" }).click();
  await sheet.getByRole("button", { name: "Send to 1" }).click();
  await expect(sheet).toBeHidden();
}

/** Ana texts back "yes" (faked with the development form); the link follows in her thread. */
async function linkFromInbox(page: Page): Promise<string> {
  await page.goto("/inbox");
  await page.locator("summary", { hasText: "Simulate an incoming text" }).click();
  const simulate = page.getByRole("form", { name: "Simulate an incoming text" });
  await simulate.getByLabel("From number").fill("(214) 555-0111");
  await simulate.getByLabel("Their text").fill("Yes I'm interested");
  await simulate.getByRole("button", { name: "Receive it" }).click();
  await expect(simulate.getByText(/^Received\./)).toBeVisible();
  await page.getByRole("list", { name: "Conversations", exact: true }).getByRole("link").filter({ hasText: "Ana Silva" }).click();
  const messages = page.getByRole("region", { name: "Ana Silva" }).getByRole("list", { name: "Messages" });
  // Sorting the reply and sending the link run in the background; the Inbox refreshes itself.
  const link = messages.getByRole("article", { name: /^Sent,/ }).filter({ hasText: "Next step for the Senior Java Developer role" });
  await expect(link).toBeVisible({ timeout: 60_000 });
  const token = /\/s\/([0-9a-f]{32})/.exec((await link.textContent()) ?? "")?.[1];
  expect(token).toBeTruthy();
  return token as string;
}

test.describe("pre-screen", () => {
  test("an interested candidate finishes the screen on a phone and the job shows the result", async ({ page, browser }) => {
    test.slow();
    await signUp(page, newOwnerAccount());
    await setUpOutreach(page);
    await importCandidates(page, CSV, 1);
    await recordTextConsent(page, "Ana Silva");
    const jobUrl = await newActiveJob(page, "Java, Spring Boot, PostgreSQL");
    await contactAna(page);
    const token = await linkFromInbox(page);

    // The candidate, on a phone, signed out.
    const phone = await browser.newContext({ viewport: PHONE, isMobile: true, hasTouch: true });
    const chat = await phone.newPage();
    const started = Date.now();
    await chat.goto(`/s/${token}`);
    const log = chat.getByRole("list", { name: "Chat" });
    await expect(log).toContainText("Hi Ana! Thanks for your interest in the Senior Java Developer role.");
    await expect(log).toContainText("automated assistant");
    const quick = chat.getByRole("group", { name: "Quick answers" });
    const say = async (text: string) => {
      await chat.getByLabel("Your answer").fill(text);
      await chat.getByRole("button", { name: "Send answer" }).click();
      await expect(log.getByRole("listitem").filter({ hasText: text }).last()).toBeVisible();
      // The phone keyboard stays up: the field keeps focus between typed answers.
      await expect(chat.getByLabel("Your answer")).toBeFocused();
    };
    const tap = async (option: string, next: string | RegExp) => {
      await quick.getByRole("button", { name: option, exact: true }).click();
      await expect(log.getByRole("listitem").last()).toContainText(next);
    };

    await expect(chat.getByRole("progressbar", { name: "Progress" })).toHaveAttribute("aria-valuemax", "10");
    await tap("Yes", "how soon could you start?");
    await tap("In 2 weeks", "What hourly rate are you looking for?");
    await say("65 an hour");
    await tap("Yes", "need visa sponsorship");
    await tap("No", "Can you work there, or are you open to relocating?");
    await tap("Yes", /Java/);
    await say("7 years of Java building payment services that handle a million transactions a day");
    await say("5 years of Spring Boot microservices for those same payment services, with REST and Kafka");
    await say("4 years designing PostgreSQL schemas and tuning slow queries on our billing database");
    // A second tab, left open on the last question.
    const stale = await phone.newPage();
    await stale.goto(`/s/${token}`);
    await expect(stale.getByLabel("Your answer")).toBeVisible();
    await tap("Yes", "Thanks, Ana, that's everything.");
    await expect(chat.getByRole("status")).toHaveText("All done. You can close this page.");
    await expect(chat.getByLabel("Your answer")).toHaveCount(0);
    expect(Date.now() - started).toBeLessThan(5 * 60_000);
    // Phone-first: nothing scrolls sideways at 390 px.
    expect(await chat.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(PHONE.width);
    // Answering in the stale tab shows the finished chat instead of an error.
    await stale.getByLabel("Your answer").fill("Yes");
    await stale.getByRole("button", { name: "Send answer" }).click();
    await expect(stale.getByRole("status")).toHaveText("All done. You can close this page.");
    await expect(stale.getByLabel("Your answer")).toHaveCount(0);
    await phone.close();

    // The recruiter sees the score and summary on the job, and the full transcript.
    await page.goto(jobUrl);
    await page.getByRole("tab", { name: "Matches" }).click();
    const result = page.getByRole("tabpanel", { name: "Matches" }).getByRole("region", { name: "Pre-screen" });
    await expect(result).toContainText("Pre-screened");
    await expect(result.getByLabel("Fit score 100 out of 100")).toBeVisible();
    const summary = result.getByRole("list", { name: "Summary" });
    await expect(summary.getByRole("listitem")).toHaveCount(5);
    await expect(summary).toContainText("Rate: wants $65/hr; the job pays up to $70/hr.");
    await expect(summary).toContainText("Skills: solid on Java, Spring Boot, PostgreSQL.");
    await result.getByRole("button", { name: "View transcript" }).click();
    const transcript = page.getByRole("dialog", { name: "Pre-screen: Ana Silva" }).getByRole("list", { name: "Transcript" });
    await expect(transcript).toContainText("65 an hour");
    await expect(transcript).toContainText("Thanks, Ana, that's everything.");
  });
});
