import { DEFAULT_APP_PATH } from "@/lib/constants";

const PLACEHOLDER_ORIGIN = "http://staffpilot.invalid";

function hasControlCharacters(value: string): boolean {
  for (let index = 0; index < value.length; index += 1) {
    const code = value.charCodeAt(index);
    if (code < 0x20 || code === 0x7f) return true;
  }
  return false;
}

/**
 * Returns `next` only when it is a same-origin relative path such as "/jobs?status=open".
 * Rejects absolute URLs, protocol-relative "//host", backslash tricks ("/\host"),
 * control characters and the auth pages themselves (open-redirect protection).
 */
export function safeNextPath(next: string | null | undefined, fallback: string = DEFAULT_APP_PATH): string {
  if (typeof next !== "string" || next.length === 0 || next.length > 2048) return fallback;
  if (!next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return fallback;
  if (hasControlCharacters(next)) return fallback;

  let url: URL;
  try {
    url = new URL(next, PLACEHOLDER_ORIGIN);
  } catch {
    return fallback;
  }
  if (url.origin !== PLACEHOLDER_ORIGIN) return fallback;
  if (url.pathname === "/login" || url.pathname === "/signup") return fallback;

  return `${url.pathname}${url.search}${url.hash}`;
}
