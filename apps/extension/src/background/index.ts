/**
 * The service worker: the only place that talks to StaffPilot (content scripts are subject to
 * the job site's CORS rules). It calls the API through the portal's own origin
 * (<portal>/api/v1, which the portal proxies), signed in with an extension token.
 *
 * Nothing is kept in variables: a service worker stops when idle, so the connection lives in
 * chrome.storage.local and is read on every message.
 */

import type { Reply, Request } from "../lib/messages";
import type { Connection, Me } from "../lib/types";
import { isAllowedPortal } from "../lib/portal";

class ApiFailure extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function connection(): Promise<Connection> {
  return (await chrome.storage.local.get(["portalOrigin", "token", "user", "agencyName"])) as Connection;
}

async function call(path: string, init: RequestInit = {}, override?: Connection): Promise<Response> {
  const { portalOrigin, token } = override ?? (await connection());
  if (!portalOrigin || !token) throw new ApiFailure("Connect StaffPilot from the extension's toolbar button.", 401);
  let response: Response;
  try {
    response = await fetch(`${portalOrigin}/api/v1${path}`, {
      ...init,
      credentials: "omit",
      headers: { Authorization: `Bearer ${token}`, Accept: "application/json", ...(init.body ? { "Content-Type": "application/json" } : {}) },
    });
  } catch {
    throw new ApiFailure(`Couldn't reach StaffPilot at ${portalOrigin}.`, 0);
  }
  if (response.ok) return response;
  let detail = `StaffPilot answered ${response.status}.`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // Not JSON: keep the status message.
  }
  if (response.status === 401 && !override) await chrome.storage.local.remove(["token", "user", "agencyName"]);
  throw new ApiFailure(detail, response.status);
}

function filenameFrom(disposition: string | null): string | null {
  if (!disposition) return null;
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (encoded?.[1]) {
    try {
      return decodeURIComponent(encoded[1]);
    } catch {
      // Fall through to the plain filename.
    }
  }
  return /filename="([^"]+)"/i.exec(disposition)?.[1] ?? null;
}

function toBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  return btoa(binary);
}

async function connect(portalOrigin: string, token: string): Promise<Me> {
  if (!isAllowedPortal(portalOrigin)) throw new ApiFailure(`${portalOrigin} isn't a StaffPilot address this extension knows.`, 400);
  const me = (await (await call("/extension/me", {}, { portalOrigin, token })).json()) as Me;
  await chrome.storage.local.set({ portalOrigin, token, user: me.user, agencyName: me.agency.name });
  return me;
}

async function handle(request: Request): Promise<unknown> {
  switch (request.type) {
    case "me":
      return (await call("/extension/me")).json();
    case "context": {
      const query = new URLSearchParams({ url: request.url.slice(0, 2000) });
      const body = (await (await call(`/extension/submissions?${query}`)).json()) as { items: unknown[] };
      return body.items;
    }
    case "resume": {
      const response = await call(`/extension/submissions/${encodeURIComponent(request.submissionId)}/resume`);
      return {
        filename: filenameFrom(response.headers.get("Content-Disposition")) ?? "Resume",
        contentType: response.headers.get("Content-Type") ?? "application/octet-stream",
        base64: toBase64(await response.arrayBuffer()),
      };
    }
    case "applied":
      return (await call(`/extension/submissions/${encodeURIComponent(request.submissionId)}/applied`, { method: "POST", body: "{}" })).json();
    case "connect":
      return connect(request.portalOrigin, request.token);
    case "disconnect":
      await chrome.storage.local.remove(["token", "user", "agencyName"]);
      return null;
  }
}

async function reply(request: Request): Promise<Reply<unknown>> {
  try {
    return { ok: true, data: await handle(request) };
  } catch (error) {
    if (error instanceof ApiFailure) return { ok: false, error: error.message, status: error.status };
    return { ok: false, error: "Something went wrong in the extension." };
  }
}

chrome.runtime.onMessage.addListener((request: Request, sender, sendResponse) => {
  // Only this extension's own pages and content scripts.
  if (sender.id !== chrome.runtime.id) return false;
  void reply(request).then(sendResponse);
  return true; // answered asynchronously
});

// The portal's Settings → Chrome extension page hands over a token after the user clicks
// Connect. Only a configured portal origin may, and only for itself.
chrome.runtime.onMessageExternal.addListener((message: unknown, sender, sendResponse) => {
  const data = message as { type?: unknown; token?: unknown; portalOrigin?: unknown } | null;
  const origin = sender.origin ?? (sender.url ? new URL(sender.url).origin : "");
  if (data?.type !== "staffpilot:connect" || typeof data.token !== "string" || data.portalOrigin !== origin || !isAllowedPortal(origin)) {
    sendResponse({ ok: false, error: "Not allowed." });
    return false;
  }
  void reply({ type: "connect", portalOrigin: origin, token: data.token }).then(sendResponse);
  return true;
});
