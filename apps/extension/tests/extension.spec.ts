import { expect, test, type Page } from "@playwright/test";

import { DICE_APPLY, GREENHOUSE, RESUME, TOKEN, launch, prepared, startMockApi, type Loaded, type MockApi } from "./helpers";

let mock: MockApi;
let loaded: Loaded;

test.beforeEach(async () => {
  mock = await startMockApi();
});

test.afterEach(async () => {
  await loaded?.context.close();
  await mock.close();
});

function panel(page: Page) {
  return page.locator("staffpilot-panel").getByRole("dialog", { name: "StaffPilot" });
}

async function fileOf(page: Page, selector: string) {
  return page.evaluate((css) => {
    const input = document.querySelector<HTMLInputElement>(css);
    const file = input?.files?.[0];
    return file ? { name: file.name, size: file.size, type: file.type } : null;
  }, selector);
}

test("fills a Greenhouse form, attaches the resume and never submits", async () => {
  loaded = await launch(mock);
  const page = await loaded.context.newPage();
  await page.goto(GREENHOUSE);

  await expect(panel(page).getByText("Prepared for this posting:")).toBeVisible();
  await panel(page).getByRole("button", { name: "Fill form" }).click();

  await expect(panel(page).getByText("Filled for Ravi Kumar:")).toBeVisible();
  await expect(page.locator("#first_name")).toHaveValue("Ravi");
  await expect(page.locator("#last_name")).toHaveValue("Kumar");
  await expect(page.locator("#email")).toHaveValue("ravi.kumar@example.com");
  await expect(page.locator("#phone")).toHaveValue("+12145550100");
  await expect(page.locator("#question_linkedin")).toHaveValue("https://www.linkedin.com/in/ravi-kumar");
  await expect(page.locator("#question_sponsor")).toHaveValue("1"); // Yes: H1B needs sponsorship
  // What the recruiter already typed stays, and questions it can't answer are left alone.
  await expect(page.locator("#location")).toHaveValue("Plano, TX");
  await expect(page.locator("#question_why")).toHaveValue("");
  await expect(page.locator("#question_hear")).toHaveValue("");
  expect(await fileOf(page, "#resume")).toEqual({ name: "Ravi Kumar - Resume.pdf", size: RESUME.length, type: "application/pdf" });
  expect(await fileOf(page, "#cover_letter")).toBeNull();
  await expect(panel(page).getByText("1 required question is left for you.")).toBeVisible();
  await expect(panel(page).getByText("Review everything, then click the site's own Submit button.")).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { __submits: number }).__submits)).toBe(0);
  expect(mock.requests.some((request) => request.path.includes("/applied"))).toBe(false);
});

test("fills a Dice apply step that renders late, through its input events", async () => {
  loaded = await launch(mock);
  const page = await loaded.context.newPage();
  await page.goto(DICE_APPLY);
  // The panel is up before the form; the recruiter fills once the step has rendered.
  await expect(page.getByLabel("First Name")).toBeVisible();

  await panel(page).getByRole("button", { name: "Fill form" }).click();
  await expect(panel(page).getByText("Filled for Ravi Kumar:")).toBeVisible();

  const state = await page.evaluate(() => (window as unknown as { __state: Record<string, string> }).__state);
  expect(state).toEqual({ firstName: "Ravi", lastName: "Kumar", email: "ravi.kumar@example.com", phone: "+12145550100", workAuth: "yes", years: "8", rate: "$65/hr" });
  expect(await fileOf(page, "#resume-upload")).toMatchObject({ name: "Ravi Kumar - Resume.pdf" });
  expect(await page.evaluate(() => (window as unknown as { __submits: number }).__submits)).toBe(0);
  const context = mock.requests.find((request) => request.path.startsWith("/api/v1/extension/submissions?"));
  expect(decodeURIComponent(context!.path)).toContain(DICE_APPLY);
  expect(context!.auth).toBe(`Bearer ${TOKEN}`);
});

test("'I submitted it' records the application in StaffPilot", async () => {
  loaded = await launch(mock);
  const page = await loaded.context.newPage();
  await page.goto(GREENHOUSE);
  await panel(page).getByRole("button", { name: "Fill form" }).click();

  await panel(page).getByRole("button", { name: "I submitted it" }).click();

  await expect(panel(page).getByText("Marked applied in StaffPilot.")).toBeVisible();
  const applied = mock.requests.filter((request) => request.method === "POST");
  expect(applied.map((request) => request.path)).toEqual([`/api/v1/extension/submissions/${prepared().id}/applied`]);
  expect(await page.evaluate(() => (window as unknown as { __submits: number }).__submits)).toBe(0);
});

test("a duplicate end client is reported, not recorded", async () => {
  mock.appliedStatus = 409;
  loaded = await launch(mock);
  const page = await loaded.context.newPage();
  await page.goto(GREENHOUSE);
  await panel(page).getByRole("button", { name: "Fill form" }).click();

  await panel(page).getByRole("button", { name: "I submitted it" }).click();

  await expect(panel(page).getByText(/already submitted to Northwind Bank/)).toBeVisible();
});

test("with several prepared, the page's own posting comes first", async () => {
  mock.items = [
    prepared({ id: "22222222-2222-4222-8222-222222222222", matches_page: false, candidate: { ...prepared().candidate, full_name: "Priya Shah", first_name: "Priya", last_name: "Shah" } }),
    prepared(),
  ];
  loaded = await launch(mock);
  const page = await loaded.context.newPage();
  await page.goto(GREENHOUSE);

  const select = panel(page).getByRole("combobox", { name: "Prepared submission" });
  await expect(select.locator("option").first()).toHaveText(/Ravi Kumar/);
  await select.selectOption({ label: "Priya Shah — Senior Java Developer (Northwind Bank)" });
  await panel(page).getByRole("button", { name: "Fill form" }).click();

  await expect(page.locator("#first_name")).toHaveValue("Priya");
});

test("a revoked token disconnects the extension", async () => {
  loaded = await launch(mock);
  await loaded.worker.evaluate(async () => chrome.storage.local.set({ token: "spx_revoked" }));
  const page = await loaded.context.newPage();
  await page.goto(GREENHOUSE);

  await expect(panel(page).getByText("Connect StaffPilot from the extension's toolbar button.")).toBeVisible();
  const stored = await loaded.worker.evaluate(async () => chrome.storage.local.get(["token", "portalOrigin"]));
  expect(stored.token).toBeUndefined();
  expect(stored.portalOrigin).toBe(mock.origin);
});

test("the portal hands over a token; other pages can't", async () => {
  loaded = await launch(mock, { connected: false });
  const portal = await loaded.context.newPage();
  await portal.goto(`${mock.origin}/connect.html`);

  const send = (page: Page, message: object) =>
    page.evaluate(
      ({ id, message }) =>
        new Promise((resolve) => {
          const runtime = (window as unknown as { chrome?: { runtime?: { sendMessage?: (id: string, m: object, cb: (r: unknown) => void) => void } } }).chrome?.runtime;
          if (!runtime?.sendMessage) return resolve("unavailable");
          runtime.sendMessage(id, message, resolve);
        }),
      { id: loaded.extensionId, message },
    );

  // The portal may only connect itself: a token for another origin is refused.
  expect(await send(portal, { type: "staffpilot:connect", token: TOKEN, portalOrigin: "https://evil.example" })).toEqual({ ok: false, error: "Not allowed." });
  const connected = (await send(portal, { type: "staffpilot:connect", token: TOKEN, portalOrigin: mock.origin })) as { ok: boolean };
  expect(connected.ok).toBe(true);
  const stored = await loaded.worker.evaluate(async () => chrome.storage.local.get(["token", "agencyName"]));
  expect(stored).toEqual({ token: TOKEN, agencyName: "Acme Staffing" });

  // A job site isn't in externally_connectable, so it can't even reach the extension.
  const site = await loaded.context.newPage();
  await site.goto(GREENHOUSE);
  expect(await send(site, { type: "staffpilot:connect", token: "spx_x", portalOrigin: "https://boards.greenhouse.io" })).toBe("unavailable");
});
