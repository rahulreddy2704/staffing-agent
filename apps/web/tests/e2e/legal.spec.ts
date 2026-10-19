import { expect, test } from "@playwright/test";

// The legal text is a draft until counsel reviews it; the page must say so.
for (const path of ["/privacy", "/terms"]) {
  test(`${path} renders and is marked as a draft`, async ({ page }) => {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("note")).toHaveText("DRAFT, pending legal review.");
  });
}
