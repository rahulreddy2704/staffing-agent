import { expect, type Locator, type Page } from "@playwright/test";

/** Unique per call, so parallel runs and reruns never collide on email addresses. */
export function uniqueId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export interface OwnerAccount {
  agencyName: string;
  name: string;
  email: string;
  password: string;
}

export function newOwnerAccount(): OwnerAccount {
  const id = uniqueId();
  return {
    agencyName: `Northwind Staffing ${id}`,
    name: "Olivia Owner",
    email: `owner-${id}@example.com`,
    password: `Owner-pass-${id}`,
  };
}

/** The desktop sidebar (the Playwright default viewport is desktop-sized). */
export function sidebar(page: Page): Locator {
  return page.getByRole("complementary", { name: "Sidebar" });
}

/** New agencies start with Recruitment off, so most specs switch it on; pass `recruitment: false` to keep it off. */
export async function signUp(page: Page, account: OwnerAccount, options: { recruitment?: boolean } = {}): Promise<void> {
  await page.goto("/signup");
  await page.getByLabel("Agency name", { exact: true }).fill(account.agencyName);
  await page.getByLabel("Your name", { exact: true }).fill(account.name);
  await page.getByLabel("Work email", { exact: true }).fill(account.email);
  await page.getByLabel("Password", { exact: true }).fill(account.password);
  await page.getByRole("button", { name: "Create workspace" }).click();
  // Signup hashes the password with Argon2id (deliberately costly). When a run starts, every
  // worker signs up at once while browsers launch, which can take several seconds on a laptop.
  await expect(page).toHaveURL(/\/onboarding$/, { timeout: 30_000 });
  if (options.recruitment !== false) {
    const response = await page.request.patch("/api/v1/agency/settings", { data: { recruitment_enabled: true } });
    expect(response.ok()).toBeTruthy();
    await page.reload(); // the sidebar was drawn without Jobs, Inbox and Submittals
  }
}

export async function logIn(page: Page, email: string, password: string): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

export async function signOut(page: Page): Promise<void> {
  await sidebar(page).getByRole("button", { name: /account menu/i }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
}

/** Records the manual vendor exchange; these buttons do not send an email. */
export async function confirmVendor(page: Page): Promise<void> {
  const card = page.locator('[aria-labelledby="vendor-contact-title"]');
  await expect(card.getByRole("button", { name: "Mark as sent", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Apply a consultant", exact: true })).toHaveCount(0);
  await card.getByRole("button", { name: "Mark as sent", exact: true }).click();
  await card.getByLabel("Vendor reply (optional)").fill("The vendor confirmed the role is open and the stated terms apply.");
  await card.getByRole("button", { name: "Mark as replied", exact: true }).click();
  await card.getByRole("button", { name: "Confirm the role is open", exact: true }).click();
  await expect(card.getByText("Confirmed open. You can apply a consultant now.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Apply a consultant", exact: true })).toBeVisible();
}
