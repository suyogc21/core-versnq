import type { NextConfig } from "next";

/**
 * Security headers on every page. Stops other sites from embedding our pages (fake look-alike
 * login pages), MIME sniffing and leaking full URLs (with tokens) to other sites.
 * HSTS is added by the HTTPS proxy in production.
 */
// Scripts only from our own site (no outside script can be slipped in), no plugins, no <base>
// tricks. Inline scripts stay allowed: Next.js needs them unless every page is rendered per
// request with a nonce, too slow for this server. Dev also needs eval (React's debugging).
const SCRIPTS = `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}; object-src 'none'; base-uri 'self'`;

const SECURITY_HEADERS = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: `frame-ancestors 'none'; ${SCRIPTS}` },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone", // the production image (Dockerfile) runs the standalone server
  async headers() {
    return [{ source: "/:path*", headers: SECURITY_HEADERS }];
  },
};

export default nextConfig;
