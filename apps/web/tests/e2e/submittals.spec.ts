import { expect, test } from "@playwright/test";

import { newOwnerAccount, signUp } from "./helpers";
import { importCandidates, newActiveJob } from "./outreach-setup";

// Building a pack needs a parsed resume, and parsing a resume needs an AI key, which CI doesn't
// have. So the browser checks the queue, the settings and the Submittal button's answer; the
// pack itself, approving, emailing and status tracking are covered by the API tests
// (apps/api/tests/modules/submittals).
const CSV = [
  "First Name,Last Name,Email,Mobile Phone,Title,City,State,Skills",
  'Ana,Silva,ana.silva@example.com,(214) 555-0111,Java Developer,Dallas,TX,"Java, Spring Boot"',
].join("\n");

test.describe("submittals", () => {
  test("the approval queue starts empty and the duplicate window is an agency setting", async ({ page }) => {
    await signUp(page, newOwnerAccount());

    await page.goto("/submittals");
    await expect(page.getByRole("heading", { name: "Submittals", level: 1 })).toBeVisible();
    const views = page.getByRole("navigation", { name: "Submittal views" });
    await expect(views.getByRole("link", { name: "Waiting for approval (0)" })).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("heading", { name: "Nothing waiting for approval" })).toBeVisible();
    await views.getByRole("link", { name: "Sent" }).click();
    await expect(page).toHaveURL(/\/submittals\?status=sent$/);
    await expect(page.getByRole("heading", { name: "No submittals yet" })).toBeVisible();

    await page.goto("/settings/submittals");
    const form = page.getByRole("form", { name: "Submittal settings" });
    await expect(form.getByLabel("Days")).toHaveValue("30");
    await form.getByLabel("Days").fill("14");
    await form.getByRole("button", { name: "Save submittal settings" }).click();
    await expect(form.getByText("Saved.")).toBeVisible();
    await page.reload();
    await expect(page.getByRole("form", { name: "Submittal settings" }).getByLabel("Days")).toHaveValue("14");
  });

  test("making a submittal from a match explains a missing resume", async ({ page }) => {
    await signUp(page, newOwnerAccount());
    await importCandidates(page, CSV, 1);
    await newActiveJob(page);

    await page.getByRole("tab", { name: "Matches" }).click();
    const panel = page.getByRole("tabpanel", { name: "Matches" });
    await panel.getByRole("button", { name: "Make a submittal for Ana Silva" }).click();

    await expect(panel.getByText("This candidate has no parsed resume. Upload one first.")).toBeVisible();
    await expect(page).toHaveURL(/\/jobs\/[0-9a-f-]{36}$/);
  });
});
