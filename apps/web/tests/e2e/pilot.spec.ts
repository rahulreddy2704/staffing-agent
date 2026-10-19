import { expect, test } from "@playwright/test";

import { logIn, newOwnerAccount, signOut, signUp, uniqueId } from "./helpers";

// R1 pilot readiness: legal pages, account upkeep and data requests.

test("the legal pages are public drafts linked from sign-up", async ({ page }) => {
  await page.goto("/signup");
  await expect(page.getByText("By creating a workspace you agree to the")).toBeVisible();
  await page.getByRole("main").getByRole("link", { name: "Privacy Policy" }).click();
  await expect(page).toHaveURL(/\/privacy$/);
  await expect(page.getByRole("heading", { level: 1, name: "Privacy Policy" })).toBeVisible();
  await expect(page.getByText("DRAFT TEMPLATE: replace with text reviewed by your counsel.")).toBeVisible();
  await page.getByRole("contentinfo").getByRole("link", { name: "Terms" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Terms of Service" })).toBeVisible();
});

test("an owner changes their password, and resets and deactivates a teammate", async ({ page, browser, baseURL }) => {
  const owner = newOwnerAccount();
  await signUp(page, owner);

  // Change password, then sign in with the new one.
  await page.goto("/settings/account");
  const newPassword = `New-pass-${uniqueId()}`;
  await page.getByLabel("Current password").fill(owner.password);
  await page.getByLabel("New password").fill(newPassword);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed.")).toBeVisible();
  await signOut(page);
  await logIn(page, owner.email, newPassword);
  await expect(page).toHaveURL(/\/dashboard$/);

  // Invite a recruiter, who accepts in another browser.
  const recruiterEmail = `recruiter-${uniqueId()}@example.com`;
  await page.goto("/settings/team");
  await page.getByLabel("Email address", { exact: true }).fill(recruiterEmail);
  await page.getByLabel("Role", { exact: true }).selectOption("recruiter");
  await page.getByRole("button", { name: "Send invite" }).click();
  const inviteUrl = new URL(await page.getByLabel("Invite link", { exact: true }).inputValue(), baseURL);
  const other = await browser.newContext({ baseURL });
  try {
    const recruiter = await other.newPage();
    await recruiter.goto(inviteUrl.pathname);
    await recruiter.getByLabel("Your name", { exact: true }).fill("Riley Recruiter");
    await recruiter.getByLabel("Password", { exact: true }).fill(`Recruiter-pass-${uniqueId()}`);
    await recruiter.getByRole("button", { name: "Accept invite" }).click();
    await expect(recruiter).toHaveURL(/\/dashboard$/);

    // A reset link the owner passes on sets a new password.
    await page.reload();
    await page.getByRole("button", { name: "Make a password reset link for Riley Recruiter" }).click();
    const resetField = page.getByRole("textbox", { name: "Password reset link for Riley Recruiter", exact: true });
    await expect(resetField).toHaveValue(/\/reset\//);
    const resetUrl = new URL(await resetField.inputValue(), baseURL);
    const reset = await browser.newContext({ baseURL });
    try {
      const resetPage = await reset.newPage();
      await resetPage.goto(resetUrl.pathname);
      await expect(resetPage.getByText(`For ${recruiterEmail}`)).toBeVisible();
      await resetPage.getByLabel("New password").fill(`Reset-pass-${uniqueId()}`);
      await resetPage.getByRole("button", { name: "Set password" }).click();
      await expect(resetPage.getByRole("heading", { name: "Password changed" })).toBeVisible();
    } finally {
      await reset.close();
    }

    // Deactivating signs the recruiter out on their next request.
    await page.getByRole("button", { name: "Deactivate Riley Recruiter" }).click();
    await expect(page.getByRole("button", { name: "Reactivate Riley Recruiter" })).toBeVisible();
    await recruiter.goto("/candidates");
    await expect(recruiter).toHaveURL(/\/login/);
  } finally {
    await other.close();
  }
});

test("an owner exports and deletes a candidate", async ({ page }) => {
  await signUp(page, newOwnerAccount());
  await page.goto("/candidates/import");
  await page.getByRole("tab", { name: "Import a CSV" }).click();
  await page.getByLabel("CSV export from your ATS").setInputFiles({
    name: "one.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("Name,Email,SMS Opt In\nDana Delete,dana@example.com,Yes\n"),
  });
  await page.getByRole("button", { name: "Continue to column mapping" }).click();
  // The opt-in column is ignored unless the importer confirms the agency holds consent.
  await expect(page.getByText("Without this, the SMS opt-in column is ignored")).toBeVisible();
  await page.getByRole("button", { name: "Import 1 row" }).click();
  await page.getByRole("link", { name: "View candidates" }).click();
  await page.getByRole("table", { name: "Candidates" }).getByRole("link", { name: "Dana Delete" }).click();
  await expect(page.getByRole("region", { name: "Profile" }).getByText("No consent to text messages recorded")).toBeVisible();

  const requests = page.getByRole("region", { name: "Data requests" });
  const download = page.waitForEvent("download");
  await requests.getByRole("link", { name: "Export data" }).click();
  expect((await download).suggestedFilename()).toMatch(/^candidate-.+\.json$/);

  page.once("dialog", (dialog) => void dialog.accept());
  await requests.getByRole("button", { name: "Delete candidate" }).click();
  await expect(page).toHaveURL(/\/candidates$/);
  await expect(page.getByRole("heading", { name: "No candidates yet" })).toBeVisible();
});
