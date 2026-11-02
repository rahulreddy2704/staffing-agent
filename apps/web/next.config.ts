import type { NextConfig } from "next";

/**
 * Where the Next.js server reaches the FastAPI backend (http://api:8000 in Docker).
 * The browser only ever calls same-origin /api/*, which is proxied here, so the
 * httpOnly session cookie stays first-party and the API origin is never exposed.
 *
 * `next build` resolves rewrites at build time, so API_INTERNAL_URL must also be set
 * when building the production image (see the Dockerfile build arg).
 */
const apiInternalUrl = (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/+$/, "");

const isDev = process.env.NODE_ENV !== "production";

// 'unsafe-inline' for scripts and styles stays until nonces come from middleware: Next.js
// emits inline hydration scripts and style tags. Everything else is locked to 'self'.
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "frame-src 'self'",
  "frame-ancestors 'none'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  // apps/web is self-contained. Pin the tracing root so a stray lockfile in a parent
  // directory can't change the standalone layout (server.js must sit at its root).
  outputFileTracingRoot: process.cwd(),
  poweredByHeader: false,
  experimental: {
    // shadcn components import primitives from the `radix-ui` barrel. Without this, a server
    // component importing `Slot` pulls every Radix primitive into the client bundle.
    optimizePackageImports: ["radix-ui"],
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiInternalUrl}/api/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default nextConfig;
