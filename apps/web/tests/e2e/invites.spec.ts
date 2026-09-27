import { expect, test } from "@playwright/test";

import { newOwnerAccount, sidebar, signUp, uniqueId } from "./helpers";

test("an owner invites a recruiter who accepts and joins the team", async ({ page, browser, baseURL }) => {
  const owner = newOwnerAccount();
  const recruiter = {
    name: "Riley Recruiter",
    email: `recruiter-${uniqueId()}@example.com`,
    password: `Recruiter-pass-${uniqueId()}`,
  };

  // Owner: sign up, then Settings -> Team.
  await signUp(page, owner);
  await sidebar(page).getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings\/team$/);
  await expect(page.getByRole("heading", { level: 1, name: "Team", exact: true })).toBeVisible();

  // Invite the recruiter.
  await page.getByLabel("Email address", { exact: true }).fill(recruiter.email);
  await page.getByLabel("Role", { exact: true }).selectOption("recruiter");
  await page.getByRole("button", { name: "Send invite" }).click();

  // Read the invite URL shown in the UI.
  const inviteLink = page.getByLabel("Invite link", { exact: true });
  await expect(inviteLink).toBeVisible();
  const inviteUrl = new URL(await inviteLink.inputValue(), baseURL);
  expect(inviteUrl.pathname).toMatch(/^\/invite\/[^/]+$/);

  const pendingInvites = page.getByRole("table", { name: "Pending invites" });
  await expect(pendingInvites.getByRole("cell", { name: recruiter.email, exact: true })).toBeVisible();

  // Recruiter: open the link in a fresh browser context (no owner session).
  // Only the path is reused, so this works even if the API builds links with another host.
  const recruiterContext = await browser.newContext({ baseURL });
  try {
    const recruiterPage = await recruiterContext.newPage();
    await recruiterPage.goto(`${inviteUrl.pathname}${inviteUrl.search}`);

    await expect(recruiterPage.getByRole("heading", { level: 1, name: /^Join / })).toContainText(owner.agencyName);
    await expect(recruiterPage.getByLabel("Email", { exact: true })).toHaveValue(recruiter.email);
    await recruiterPage.getByLabel("Your name", { exact: true }).fill(recruiter.name);
    await recruiterPage.getByLabel("Password", { exact: true }).fill(recruiter.password);
    await recruiterPage.getByRole("button", { name: "Accept invite" }).click();

    await expect(recruiterPage).toHaveURL(/\/dashboard$/);
    await expect(recruiterPage.getByRole("heading", { level: 1, name: /^Welcome, Riley/ })).toBeVisible();

    // Recruiters see the members table but no invite form.
    await recruiterPage.goto("/settings/team");
    await expect(recruiterPage.getByRole("heading", { level: 1, name: "Team", exact: true })).toBeVisible();
    const members = recruiterPage.getByRole("table", { name: "Team members" });
    await expect(members.getByRole("cell", { name: owner.email, exact: true })).toBeVisible();
    await expect(members.getByRole("cell", { name: recruiter.email, exact: true })).toBeVisible();
    await expect(recruiterPage.getByRole("button", { name: "Send invite" })).toHaveCount(0);
    await expect(recruiterPage.getByLabel("Email address", { exact: true })).toHaveCount(0);
    await expect(recruiterPage.getByRole("heading", { name: "Invite teammate" })).toHaveCount(0);
  } finally {
    await recruiterContext.close();
  }
});
