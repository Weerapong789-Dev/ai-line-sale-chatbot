/**
 * AWS Node.js production server entry.
 * Serves static assets from dist-aws/client/ and SSR via TanStack Start.
 *
 * Usage:  node server.mjs
 * Port:   PORT env var (default 3000)
 */
import { serve } from "srvx";
import server from "./dist-aws/server/server.js";
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  contentTypeFor,
  isProxyPath,
  jsonError,
  resolveAssetPath,
  withSecurityHeaders,
} from "./server-utils.mjs";

const __dirname = fileURLToPath(new URL(".", import.meta.url));
const clientDir = join(__dirname, "dist-aws/client");
const PORT = parseInt(process.env.PORT ?? "3000", 10);

// Proxy the dashboard's API paths (/dashboard-data, /bot-controls) → backend (API_BASE env var, set at App Runner / ECS runtime)
const API_BASE = (process.env.API_BASE ?? process.env.VITE_API_BASE ?? "").replace(/\/+$/, "");
const PROXY_TIMEOUT_MS = 30_000;

async function proxyToBackend(request) {
  const url = new URL(request.url);
  const init = {
    method: request.method,
    headers: { "Content-Type": "application/json" },
    signal: AbortSignal.timeout(PROXY_TIMEOUT_MS),
  };
  if (request.method !== "GET" && request.method !== "HEAD") {
    init.body = await request.text();
  }
  const upstream = await fetch(`${API_BASE}${url.pathname}${url.search}`, init);
  return new Response(await upstream.arrayBuffer(), {
    status: upstream.status,
    headers: { "Content-Type": upstream.headers.get("Content-Type") ?? "application/json" },
  });
}

async function handle(request) {
  const url = new URL(request.url);

  // Hashed static assets (immutable caching). Paths outside dist-aws/client are refused.
  const filePath = resolveAssetPath(clientDir, url.pathname);
  if (filePath) {
    try {
      const content = await readFile(filePath);
      return new Response(content, {
        headers: {
          "Content-Type": contentTypeFor(filePath),
          "Cache-Control": "public, max-age=31536000, immutable",
        },
      });
    } catch {
      // Asset not found — fall through to SSR (renders the 404 page)
    }
  }

  if (API_BASE && isProxyPath(url.pathname)) {
    try {
      return await proxyToBackend(request);
    } catch (err) {
      console.error("[proxy] upstream request failed:", err);
      return jsonError(502, "Upstream service unavailable");
    }
  }

  return server.fetch(request);
}

serve({
  port: PORT,
  hostname: "0.0.0.0",
  async fetch(request) {
    try {
      return withSecurityHeaders(await handle(request));
    } catch (err) {
      console.error("[server] unhandled error:", err);
      return withSecurityHeaders(jsonError(500, "Internal server error"));
    }
  },
});

console.log(`✓ Server running at http://0.0.0.0:${PORT}`);
