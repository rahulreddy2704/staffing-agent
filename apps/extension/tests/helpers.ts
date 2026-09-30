import { readFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import path from "node:path";

import { chromium, type BrowserContext, type Worker } from "@playwright/test";

import type { PreparedSubmission } from "../src/lib/types";

export const TOKEN = "spx_test-token-0123456789abcdefghijklmnopqrstuvwx";
export const DIST = path.join(__dirname, "..", "dist-test");
export const RESUME = Buffer.from("%PDF-1.4\n% Ravi Kumar resume\n");
export const DICE_APPLY = "https://www.dice.com/job-applications/1a2b3c4d-0000-4000-8000-000000000001/wizard";
export const GREENHOUSE = "https://boards.greenhouse.io/northwind/jobs/4012345";

export function fixture(name: string): string {
  return readFileSync(path.join(__dirname, "fixtures", name), "utf-8");
}

export function prepared(overrides: Partial<PreparedSubmission> = {}): PreparedSubmission {
  return {
    id: "11111111-1111-4111-8111-111111111111",
    status: "ready",
    method: "portal",
    posting_url: "https://www.dice.com/job-detail/1a2b3c4d-0000-4000-8000-000000000001",
    matches_page: true,
    job: { id: "j1", title: "Senior Java Developer" },
    end_client: "Northwind Bank",
    candidate: {
      id: "c1",
      full_name: "Ravi Kumar",
      first_name: "Ravi",
      last_name: "Kumar",
      email: "ravi.kumar@example.com",
      phone: "+12145550100",
      city: "Dallas",
      state: "TX",
      country: "US",
      linkedin_url: "https://www.linkedin.com/in/ravi-kumar",
      title: "Java Developer",
      years_experience: "8.0",
      work_authorization: "H1B",
      requires_sponsorship: true,
      availability: "Immediately",
    },
    rate: { amount: "65.00", unit: "hour" },
    resume: { filename: "Ravi Kumar - Resume.pdf", content_type: "application/pdf", kind: "base" },
    ...overrides,
  };
}

export interface MockApi {
  origin: string;
  requests: { method: string; path: string; auth: string | undefined }[];
  items: PreparedSubmission[];
  appliedStatus: number;
  close: () => Promise<void>;
}

/** A stand-in for StaffPilot's /api/v1/extension endpoints (and a portal page for connecting). */
export async function startMockApi(): Promise<MockApi> {
  const state: Omit<MockApi, "origin" | "close"> = { requests: [], items: [prepared()], appliedStatus: 200 };
  const server: Server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://127.0.0.1");
    const auth = request.headers.authorization;
    state.requests.push({ method: request.method ?? "GET", path: url.pathname + url.search, auth });
    const json = (status: number, body: unknown) => {
      response.writeHead(status, { "Content-Type": "application/json" });
      response.end(JSON.stringify(body));
    };
    if (url.pathname === "/connect.html") {
      response.writeHead(200, { "Content-Type": "text/html" });
      response.end("<!doctype html><title>StaffPilot</title><p>Portal</p>");
      return;
    }
    if (auth !== `Bearer ${TOKEN}`) return json(401, { detail: "The extension was disconnected. Connect it again from StaffPilot." });
    if (url.pathname === "/api/v1/extension/me") {
      return json(200, { user: { id: "u1", name: "Riley Recruiter", email: "riley@acme.example" }, agency: { id: "a1", name: "Acme Staffing" } });
    }
    if (url.pathname === "/api/v1/extension/submissions") return json(200, { items: state.items });
    const resume = /^\/api\/v1\/extension\/submissions\/([^/]+)\/resume$/.exec(url.pathname);
    if (resume) {
      response.writeHead(200, {
        "Content-Type": "application/pdf",
        "Content-Disposition": `attachment; filename="Ravi Kumar - Resume.pdf"; filename*=UTF-8''Ravi%20Kumar%20-%20Resume.pdf`,
      });
      response.end(RESUME);
      return;
    }
    const applied = /^\/api\/v1\/extension\/submissions\/([^/]+)\/applied$/.exec(url.pathname);
    if (applied && request.method === "POST") {
      if (state.appliedStatus !== 200) return json(state.appliedStatus, { detail: "Ravi Kumar was already submitted to Northwind Bank on 2026-09-28." });
      return json(200, { id: applied[1], status: "applied", applied_at: "2026-09-29T10:00:00Z" });
    }
    json(404, { detail: "Not found." });
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address() as AddressInfo;
  const mock = state as MockApi;
  mock.origin = `http://127.0.0.1:${port}`;
  mock.close = () => new Promise((resolve) => server.close(() => resolve()));
  return mock;
}

export interface Loaded {
  context: BrowserContext;
  worker: Worker;
  extensionId: string;
}

/** Chromium with the built test extension, pointed at the mock API. */
export async function launch(mock: MockApi, { connected = true } = {}): Promise<Loaded> {
  const context = await chromium.launchPersistentContext("", {
    channel: "chromium",
    headless: true,
    args: [`--disable-extensions-except=${DIST}`, `--load-extension=${DIST}`],
  });
  const worker = context.serviceWorkers()[0] ?? (await context.waitForEvent("serviceworker"));
  const extensionId = new URL(worker.url()).host;
  await worker.evaluate(
    async ({ origin, token }) => {
      const values: Record<string, string> = { portalOrigin: origin };
      if (token) values.token = token;
      await chrome.storage.local.set(values);
    },
    { origin: mock.origin, token: connected ? TOKEN : null },
  );
  await context.route("https://www.dice.com/**", (route) => route.fulfill({ contentType: "text/html", body: fixture("dice.html") }));
  await context.route("https://boards.greenhouse.io/**", (route) => route.fulfill({ contentType: "text/html", body: fixture("greenhouse.html") }));
  return { context, worker, extensionId };
}
