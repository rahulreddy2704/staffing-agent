/**
 * The StaffPilot portals this build may talk to, fixed at build time from PORTAL_ORIGINS
 * (scripts/build.mjs replaces __PORTAL_ORIGINS__). The same list is the manifest's
 * host_permissions and externally_connectable, so the extension can't be pointed elsewhere.
 */

declare const __PORTAL_ORIGINS__: string[];

export function portalOrigins(): string[] {
  return __PORTAL_ORIGINS__;
}

/** Match patterns ignore ports, so "http://127.0.0.1" allows any port on that host. */
export function isAllowedPortal(origin: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(origin);
  } catch {
    return false;
  }
  if (parsed.origin !== origin) return false;
  return portalOrigins().some((allowed) => {
    const base = new URL(allowed);
    return base.protocol === parsed.protocol && base.hostname === parsed.hostname && (base.port === "" || base.port === parsed.port);
  });
}

/** Only http(s) links are opened. */
export function safeLink(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? parsed.href : null;
  } catch {
    return null;
  }
}
