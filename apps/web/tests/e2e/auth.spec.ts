import { expect, test } from "@playwright/test";

import { logIn, newOwnerAccount, sidebar, signOut, signUp } from "./helpers";

test.describe("auth", () => {
  test("visiting /dashboard signed out redirects to /login", async ({ page }) => {
    await page.goto("/dashboard");

    await expect(page).toHaveURL(/\/login\?next=%2Fdashboard$/);
    await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
  });

  test("signup lands on the dashboard with the agency shell and recent activity", async ({ page }) => {
    const owner = newOwnerAccount();

    await signUp(page, owner);

    await page.goto("/dashboard");
    await expect(page.getByRole("heading", { level: 1, name: /^Welcome, Olivia/ })).toBeVisible();
    await expect(sidebar(page).getByText(owner.agencyName, { exact: true })).toBeVisible();
    // Derived from the agency.created activity.
    const recentActivity = page.getByRole("region", { name: "Recent activity" });
    await expect(recentActivity.getByText(/^Created the agency/)).toBeVisible();
  });

  test("sign out, then log back in with the same credentials", async ({ page }) => {
    const owner = newOwnerAccount();
    await signUp(page, owner);

    await signOut(page);
    // The session is gone: app routes bounce to /login again.
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login/);

    await logIn(page, owner.email, owner.password);

    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(page.getByRole("heading", { level: 1, name: /^Welcome/ })).toBeVisible();
  });

  test("a wrong password shows an error", async ({ page, request }) => {
    const owner = newOwnerAccount();
    // Create the account through the API (separate cookie jar from `page`).
    const signup = await request.post("/api/v1/auth/signup", {
      data: {
        agency_name: owner.agencyName,
        name: owner.name,
        email: owner.email,
        password: owner.password,
      },
    });
    expect(signup.status()).toBe(201);

    await logIn(page, owner.email, `${owner.password}-wrong`);

    await expect(page.getByText("Invalid email or password.")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });
});
