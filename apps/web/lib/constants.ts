/** Product name shown in the UI. "StaffPilot" is a working name: rebrand here. */
export const APP_NAME = "StaffPilot";

/** httpOnly session cookie set by the API on signup, login and invite accept. */
export const SESSION_COOKIE = "sp_session";

/** Same-origin API prefix. Next.js rewrites /api/* to API_INTERNAL_URL (see next.config.ts). */
export const API_PREFIX = "/api/v1";

/** Where users land after signing in when there is no valid ?next= path. */
export const DEFAULT_APP_PATH = "/dashboard";

/** App routes that need a session. Keep in sync with the matcher in proxy.ts. */
export const PROTECTED_PREFIXES = [
  "/dashboard",
  "/onboarding",
  "/jobs",
  "/candidates",
  "/submittals",
  "/inbox",
  "/interviews",
  "/reactivation",
  "/settings",
] as const;
