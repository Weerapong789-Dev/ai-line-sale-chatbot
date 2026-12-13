// Helpers for server.mjs (kept separate so they can be unit-tested with Vitest).
import { extname, resolve, sep } from "node:path";

/** API paths the dashboard calls; forwarded to the backend when API_BASE is set. */
const PROXY_PATHS = ["/dashboard-data", "/bot-controls"];

/**
 * Security headers added to every response. No `script-src` CSP: TanStack Start
 * SSR emits inline hydration scripts, so only clickjacking / plugin / base-URI
 * restrictions are enforced here.
 */
export const SECURITY_HEADERS = {
  "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
  "X-Frame-Options": "DENY",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
};

const MIME = {
  ".js": "application/javascript",
  ".mjs": "application/javascript",
  ".css": "text/css",
  ".html": "text/html; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".ico": "image/x-icon",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".json": "application/json",
  ".webp": "image/webp",
};

/** @param {string} pathname */
export function isProxyPath(pathname) {
  return PROXY_PATHS.some((p) => pathname === p || pathname.startsWith(p + "/"));
}

/**
 * Map a request path to a file inside `clientDir`, or `null` if it would escape it.
 * @param {string} clientDir absolute directory of the built client assets
 * @param {string} pathname URL pathname (already normalised by the URL parser)
 * @returns {string | null}
 */
export function resolveAssetPath(clientDir, pathname) {
  if (!pathname.startsWith("/assets/")) return null;
  let decoded;
  try {
    decoded = decodeURIComponent(pathname);
  } catch {
    return null;
  }
  if (decoded.includes("\0")) return null;
  const root = resolve(clientDir);
  const filePath = resolve(root, "." + decoded);
  return filePath.startsWith(root + sep) ? filePath : null;
}

/** @param {string} filePath */
export function contentTypeFor(filePath) {
  return MIME[extname(filePath)] ?? "application/octet-stream";
}

/**
 * Copy a response, adding the security headers (keeps any header the app set).
 * @param {Response} response
 * @returns {Response}
 */
export function withSecurityHeaders(response) {
  const headers = new Headers(response.headers);
  for (const [name, value] of Object.entries(SECURITY_HEADERS)) {
    if (!headers.has(name)) headers.set(name, value);
  }
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}

/** Generic JSON error body — internal error details are logged, never returned. */
export function jsonError(status, message) {
  return new Response(JSON.stringify({ error: message }), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
