import { NextResponse, type NextRequest } from "next/server";

import { PROTECTED_PREFIXES, SESSION_COOKIE } from "@/lib/constants";

/**
 * Cheap edge check: app routes without a session cookie go to /login?next=<path>.
 * The cookie is validated for real by the (app) layout via GET /auth/me.
 * Public pages (/invite/[token], /reset/[token] for an admin-made password reset link,
 * /u/[token] for unsubscribing from outreach email, /s/[token] for a candidate's pre-screen
 * chat, and /privacy and /terms) are left out of the matcher, so they never need a session.
 * /login and /signup are deliberately not handled here: with a stale cookie,
 * redirecting them to /dashboard would loop.
 */

function isProtected(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  if (pathname === "/") {
    const url = request.nextUrl.clone();
    url.pathname = "/dashboard";
    url.search = "";
    return NextResponse.redirect(url);
  }

  if (isProtected(pathname) && !request.cookies.get(SESSION_COOKIE)?.value) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    url.searchParams.set("next", `${pathname}${search}`);
    return NextResponse.redirect(url);
  }

  return NextResponse.next();
}

export const config = {
  // Must be static literals. Keep in sync with PROTECTED_PREFIXES in lib/constants.ts.
  matcher: [
    "/",
    "/dashboard/:path*",
    "/onboarding/:path*",
    "/jobs/:path*",
    "/candidates/:path*",
    "/submittals/:path*",
    "/inbox/:path*",
    "/interviews/:path*",
    "/reactivation/:path*",
    "/settings/:path*",
  ],
};
