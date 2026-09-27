import "server-only";

import { cookies } from "next/headers";
import { redirect, unstable_rethrow } from "next/navigation";
import { cache } from "react";

import { API_PREFIX, SESSION_COOKIE } from "@/lib/constants";
import { parseApiError } from "@/lib/errors";
import type { Me } from "@/lib/types";

/**
 * Server-side API access for server components. Talks to API_INTERNAL_URL directly
 * (never through the browser) and forwards the caller's session cookie. Never cached.
 */

const REQUEST_TIMEOUT_MS = 10_000;

export class ServerApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ServerApiError";
    this.status = status;
  }
}

function apiBaseUrl(): string {
  return (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/+$/, "");
}

async function readSessionCookie(): Promise<string | undefined> {
  const store = await cookies();
  return store.get(SESSION_COOKIE)?.value || undefined;
}

async function readPayload(response: Response): Promise<unknown> {
  if (response.status === 204) return undefined;
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** Low-level fetch to the API with the forwarded `Cookie: sp_session=<value>` header. */
export async function serverFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const session = await readSessionCookie();
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body !== undefined && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (session) headers.set("Cookie", `${SESSION_COOKIE}=${session}`);

  return fetch(`${apiBaseUrl()}${API_PREFIX}${path}`, {
    ...init,
    headers,
    cache: "no-store",
    signal: init.signal ?? AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
}

/**
 * JSON helper for signed-in pages: redirects to /login on 401 and throws
 * ServerApiError for any other failure (caught by the nearest error.tsx).
 */
export async function serverApi<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await serverFetch(path, init);
  if (response.status === 401) redirect("/login");

  const payload = await readPayload(response);
  if (!response.ok) {
    const { message } = parseApiError(response.status, payload);
    throw new ServerApiError(
      response.status,
      `${init?.method ?? "GET"} ${API_PREFIX}${path} failed (${response.status}): ${message}`,
    );
  }
  return payload as T;
}

/**
 * The signed-in user and agency, or null when there is no valid session (no cookie or 401).
 * Throws ServerApiError when the API answers with anything else. Wrapped in React cache()
 * so the (app) layout and its pages share one /auth/me call per request.
 */
export const getSession = cache(async (): Promise<Me | null> => {
  const session = await readSessionCookie();
  if (!session) return null;

  const response = await serverFetch("/auth/me");
  if (response.status === 401) return null;
  if (!response.ok) {
    throw new ServerApiError(response.status, `GET ${API_PREFIX}/auth/me failed (${response.status})`);
  }
  return (await response.json()) as Me;
});

/**
 * For the public login/signup pages: like getSession, but an unreachable or failing API
 * counts as signed out, so the form still renders.
 */
export async function getSessionOrNull(): Promise<Me | null> {
  // Read the cookie outside try/catch so Next.js sees the dynamic API usage.
  const session = await readSessionCookie();
  if (!session) return null;
  try {
    return await getSession();
  } catch (error) {
    unstable_rethrow(error);
    console.error("[auth] Could not verify the session", error);
    return null;
  }
}
