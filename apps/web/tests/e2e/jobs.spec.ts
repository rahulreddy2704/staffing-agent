import { expect, test } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";

// The API under test must run with INBOUND_WEBHOOK_SECRET set to this value (CI sets it).
const INBOUND_SECRET = process.env.E2E_INBOUND_SECRET ?? "e2e-inbound-secret-0123456789abcdef0123";

const JD = [
  "Senior Java Developer - Contoso Health",
  "Location: Dallas, TX (hybrid, 3 days onsite)",
  "Duration: 6 months, likely extension",
  "Required: 7+ years; Java, Spring Boot, PostgreSQL",
  "Nice to have: Kafka",
  "Max pay rate: $70/hr W2. USC/GC only. No C2C.",
].join("\n");

test.describe("jobs", () => {
  test("type in a job order, activate it and move it through its statuses", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await page.goto("/jobs");
    await expect(page.getByRole("heading", { name: "No open job orders" })).toBeVisible();
    await page.getByRole("link", { name: "New job order" }).click();

    await page.getByRole("tab", { name: "Fill in a form" }).click();
    const form = page.getByRole("form", { name: "New job order" });
    await form.getByLabel("Job title").fill("Forklift Operator");
    await form.getByLabel("Must-have skills").fill("Forklift certification, OSHA 10");
    await form.getByLabel("Work arrangement").selectOption("onsite");
    await form.getByLabel("City").fill("Phoenix");
    await form.getByLabel("State").fill("AZ");
    await form.getByLabel("Pay up to").fill("22.50");
    await form.getByLabel("US citizen").check();
    await form.getByLabel("Openings").fill("5");
    await form.getByRole("button", { name: "Save job order" }).click();

    await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
    await expect(page.getByRole("heading", { level: 1, name: "Forklift Operator" })).toBeVisible();
    await expect(page.getByText("Up to $22.50/hr")).toBeVisible();
    await page.getByRole("button", { name: "Activate job" }).click();
    await expect(page.getByText("Active", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Put on hold" }).click();
    await expect(page.getByText("On hold", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Reactivate" }).click();
    // "Put on hold" only shows once the job is active again (reactivating also re-runs matching).
    await expect(page.getByRole("button", { name: "Put on hold" })).toBeVisible();
    // The server-rendered timeline updates through router.refresh().
    await expect(page.getByText("Changed the status from on hold to active")).toBeVisible();

    await page.goto("/jobs?q=forklift");
    await expect(page.getByRole("table", { name: "Jobs" }).getByRole("link")).toHaveText(["Forklift Operator"]);
  });

  test("paste a job description and review it", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await page.goto("/jobs/new");
    await page.getByLabel("Job description", { exact: true }).fill(JD);
    await page.getByRole("button", { name: "Read job order" }).click();
    await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);

    // With an AI key the requirements are read; without one (as in CI) the page says why and
    // offers to try again. Either way the draft keeps the pasted text.
    const readAgain = page.getByRole("button", { name: "Read again" });
    const mustHaves = page.getByRole("list", { name: "Skills" }).first();
    await expect(readAgain.or(mustHaves).first()).toBeVisible();
    await page.getByText("Original job order").click();
    await expect(page.getByText("USC/GC only. No C2C.")).toBeVisible();
    await expect(page.getByRole("tab", { name: "Matches" })).toBeVisible();
    await page.getByRole("tab", { name: "Matches" }).click();
    // A draft isn't matched until it's activated (tests/e2e/matching.spec.ts covers matching).
    await expect(page.getByText("Activate the job to match candidates.")).toBeVisible();
  });

  test("a job order emailed to the agency's address becomes a draft", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await page.goto("/jobs/new");
    const address = await page.getByLabel("Your agency's address").inputValue();
    expect(address).toMatch(/^jobs\+[0-9a-f]{32}@/);
    // Without INBOUND_WEBHOOK_SECRET the webhook answers 404 to every email, so fail with the fix.
    const intakeResponse = await page.request.get("/api/v1/intake-address");
    const intake = await intakeResponse.json();
    expect(intakeResponse.ok(), `intake status returned ${intakeResponse.status()}: ${JSON.stringify(intake)}`).toBeTruthy();
    expect(intake.enabled, "email intake is off: set INBOUND_WEBHOOK_SECRET on the API to the E2E_INBOUND_SECRET value").toBe(true);

    const response = await page.request.post(`/api/v1/inbound/email/${INBOUND_SECRET}`, {
      multipart: {
        from: "Priya Shah <priya@contoso-health.example>",
        to: address,
        subject: "Req 4471 - Senior Java Developer",
        text: JD,
        headers: `Message-ID: <e2e-${Date.now()}@mail.example>\nDate: Mon, 21 Sep 2026 09:14:00 -0500\n`,
        envelope: JSON.stringify({ to: [address], from: "priya@contoso-health.example" }),
        SPF: "pass",
      },
    });
    expect(response.ok()).toBeTruthy();
    expect(await response.json()).toEqual({ status: "created" });

    await page.goto("/jobs");
    await page.getByRole("table", { name: "Jobs" }).getByRole("link").first().click();
    const card = page.locator('[data-slot="card"]', { has: page.getByRole("heading", { name: "Received by email" }) });
    await expect(card.getByText("Req 4471 - Senior Java Developer")).toBeVisible();
    await expect(card.getByText(/From Priya Shah <priya@contoso-health\.example>/)).toBeVisible();
  });
});
