import { expect, test } from "@playwright/test";

import { newOwnerAccount, sidebar, signUp } from "./helpers";

// The rules fire from a Celery beat task, which the browser can't wait for. The API tests
// (apps/api/tests/modules/nudges) cover firing on schedule, stopping on a reply, quiet hours
// and the timeline. The browser checks the pages: the rule editor with its live preview, and
// the follow-up list with its sidebar entry.
test.describe("follow-ups", () => {
  test("an owner edits a rule and sees the preview; the follow-up list starts empty", async ({ page }) => {
    await signUp(page, newOwnerAccount());

    await sidebar(page).getByRole("link", { name: "Follow-ups" }).click();
    await expect(page).toHaveURL(/\/follow-ups$/);
    await expect(page.getByRole("heading", { name: "Follow-ups", level: 1 })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Nothing to follow up" })).toBeVisible();
    await expect(page.getByText("Nothing has fired in the last 24 hours.")).toBeVisible();

    await page.goto("/settings/follow-ups");
    const rules = page.getByRole("list", { name: "Follow-up rules" });
    await expect(rules.getByRole("listitem")).toHaveCount(6);
    await expect(rules.getByRole("listitem", { name: "No reply to outreach" })).toContainText("24 hours after the message went out");

    await page.getByRole("button", { name: "Edit No reply to outreach" }).click();
    const editor = page.getByRole("form", { name: "Edit No reply to outreach" });
    await expect(editor.getByLabel("Wait (hours)")).toHaveValue("24");
    await editor.getByLabel("Wait (hours)").fill("36");
    await editor.getByLabel("Message").fill("Hi {{first_name}}, still interested in {{job_title}}?");
    await expect(editor.getByText("Hi Jordan, still interested in Senior Java Developer?")).toBeVisible();
    await editor.getByLabel("Message").fill("Starts {{start_date}}");
    await expect(editor.getByRole("list", { name: "Problems" })).toContainText("start_date");
    await editor.getByLabel("Message").fill("Hi {{first_name}}, still interested in {{job_title}}?");
    await editor.getByRole("button", { name: "Save rule" }).click();

    await expect(rules.getByRole("listitem", { name: "No reply to outreach" })).toContainText("36 hours after the message went out");
    await page.getByRole("button", { name: "Turn off Ghosting risk" }).click();
    await expect(rules.getByRole("listitem", { name: "Ghosting risk" })).toContainText("Off");
    await page.reload();
    await expect(rules.getByRole("listitem", { name: "Ghosting risk" })).toContainText("Off");
    await expect(rules.getByRole("listitem", { name: "No reply to outreach" })).toContainText("36 hours");
  });

  test("the pages are for Recruitment only", async ({ page }) => {
    await signUp(page, newOwnerAccount(), { recruitment: false });
    await expect(sidebar(page).getByRole("link", { name: "Follow-ups" })).toHaveCount(0);
    await page.goto("/follow-ups");
    await expect(page.getByRole("heading", { name: "Recruitment is turned off" })).toBeVisible();
  });
});
