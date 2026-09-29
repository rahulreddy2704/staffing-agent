import { expect, test } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";

test.describe("requirement sources", () => {
  test("add a vendor inbox, see a failing run's error, then turn it off", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await page.goto("/settings/sources");
    await expect(page.getByRole("link", { name: "Requirement sources" })).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("heading", { name: "No sources yet" })).toBeVisible();

    await page.getByRole("button", { name: "Add source" }).click();
    const form = page.getByRole("form", { name: "Add a requirement source" });
    await form.getByLabel("Type", { exact: true }).selectOption("email_inbox:imap");
    await form.getByLabel("Name", { exact: true }).fill("Vendor inbox");
    // .invalid never resolves, so the run fails fast without touching a real mail server.
    await form.getByLabel("IMAP server", { exact: true }).fill("imap.staffpilot.invalid");
    await form.getByLabel("Mailbox address", { exact: true }).fill("bench@example.com");
    await form.getByLabel("App password", { exact: true }).fill("not-a-real-password");
    await form.getByRole("button", { name: "Add source" }).click();

    const card = page.getByRole("listitem").filter({ has: page.getByRole("heading", { name: /Vendor inbox/ }) });
    await expect(card).toBeVisible();
    await expect(card.getByText("Every 2 hours")).toBeVisible();

    // The scheduler (or Run now) tries it; the card shows the error and the next try.
    await card.getByRole("button", { name: "Run now" }).click();
    await expect(card.getByText("The last run failed")).toBeVisible({ timeout: 45_000 });
    await expect(card.getByText(/Couldn't find the mail server/)).toBeVisible();

    await card.getByRole("button", { name: "Runs" }).click();
    await expect(page.getByRole("dialog").getByText("Failed", { exact: true }).first()).toBeVisible();
    await page.keyboard.press("Escape");

    await card.getByRole("button", { name: "Turn off" }).click();
    await expect(card.getByText("Off", { exact: true })).toBeVisible();
  });
});
