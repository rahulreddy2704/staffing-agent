import { API_PREFIX } from "@/lib/constants";
import { parseApiError } from "@/lib/errors";
import type { FieldError } from "@/lib/types";

/**
 * Browser-side API client. Calls the same-origin /api/v1 proxy so the httpOnly
 * `sp_session` cookie travels automatically; the JWT is never read or stored here.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly fieldErrors: FieldError[];

  constructor(status: number, message: string, fieldErrors: FieldError[] = []) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.fieldErrors = fieldErrors;
  }
}

type HttpMethod = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

export interface ApiOptions {
  method?: HttpMethod;
  body?: unknown;
  signal?: AbortSignal;
}

/** Endpoints where a 401 is an expected answer (e.g. a wrong password), not an expired session. */
const PUBLIC_ENDPOINTS = new Set([
  "/auth/login",
  "/auth/signup",
  "/auth/logout",
  "/invites/preview",
  "/invites/accept",
  "/password-resets/preview",
  "/password-resets/complete",
]);

function isPublicEndpoint(path: string): boolean {
  const [pathname] = path.split("?");
  return PUBLIC_ENDPOINTS.has(pathname) || /^\/(schedule|availability)\/[^/]+(?:\/|$)/.test(pathname);
}

async function readPayload(response: Response): Promise<unknown> {
  if (response.status === 204 || response.status === 205) return undefined;
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  const { pathname, search } = window.location;
  if (pathname === "/login") return;
  // A full page load on purpose: the session is gone, so drop all client state. This helper
  // runs outside React, where there's no router to push with.
  // eslint-disable-next-line @next/next/no-location-assign-relative-destination
  window.location.assign(`/login?next=${encodeURIComponent(`${pathname}${search}`)}`);
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  const { method = "GET", body, signal } = options;
  return send<T>(path, {
    method,
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
}

/** POST a multipart form (file uploads). The browser sets the multipart Content-Type. */
export async function apiUpload<T>(path: string, form: FormData, signal?: AbortSignal): Promise<T> {
  return send<T>(path, { method: "POST", headers: { Accept: "application/json" }, body: form, signal });
}

async function send<T>(path: string, init: RequestInit): Promise<T> {
  const { signal } = init;
  let response: Response;
  try {
    response = await fetch(`${API_PREFIX}${path}`, { ...init, credentials: "same-origin", cache: "no-store" });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError(0, parseApiError(0, undefined).message);
  }

  const payload = await readPayload(response);

  if (!response.ok) {
    const { message, fieldErrors } = parseApiError(response.status, payload);
    if (response.status === 401 && !isPublicEndpoint(path)) redirectToLogin();
    throw new ApiError(response.status, message, fieldErrors);
  }

  return payload as T;
}

export interface FormErrors<F extends string> {
  /** Messages for fields the form renders. */
  fields: Partial<Record<F, string>>;
  /** Message for the form-level alert, or null when every error has a field. */
  form: string | null;
}

/** Splits an error from `api()` into inline field errors and a form-level message. */
export function formErrorsFrom<F extends string>(error: unknown, fields: readonly F[]): FormErrors<F> {
  if (!(error instanceof ApiError)) {
    return { fields: {}, form: "Something went wrong. Please try again." };
  }

  const known = new Set<string>(fields);
  const matched: Partial<Record<F, string>> = {};
  const unmatched: string[] = [];

  for (const { field, message } of error.fieldErrors) {
    if (known.has(field)) {
      const key = field as F;
      matched[key] ??= message;
    } else {
      unmatched.push(message);
    }
  }

  let form: string | null = null;
  if (error.fieldErrors.length === 0) form = error.message;
  else if (unmatched.length > 0) form = unmatched.join(" ");

  return { fields: matched, form };
}
