import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  SECURITY_HEADERS,
  isProxyPath,
  jsonError,
  resolveAssetPath,
  withSecurityHeaders,
} from "../../server-utils.mjs";

const clientDir = path.resolve("/srv/app/dist-aws/client");

describe("resolveAssetPath", () => {
  it("maps /assets/* inside the client directory", () => {
    expect(resolveAssetPath(clientDir, "/assets/index-abc.js")).toBe(
      path.join(clientDir, "assets/index-abc.js"),
    );
  });

  it.each([
    "/admin",
    "/assets/../../server.mjs",
    "/assets/..%2f..%2fserver.mjs",
    "/assets/%2e%2e/%2e%2e/etc/passwd",
    "/assets/%00.js",
    "/assets/%E0%A4%A",
  ])("refuses %s", (pathname) => {
    expect(resolveAssetPath(clientDir, pathname)).toBeNull();
  });
});

describe("isProxyPath", () => {
  it("matches API routes and sub-paths only", () => {
    expect(isProxyPath("/dashboard-data")).toBe(true);
    expect(isProxyPath("/bot-controls")).toBe(true);
    expect(isProxyPath("/dashboard-data/x")).toBe(true);
    expect(isProxyPath("/dashboard-dataleak")).toBe(false);
    // Not used by the dashboard UI → not proxied
    expect(isProxyPath("/insights")).toBe(false);
    expect(isProxyPath("/memory")).toBe(false);
    expect(isProxyPath("/admin")).toBe(false);
  });
});

describe("security headers / error responses", () => {
  it("adds every security header without overwriting app headers", async () => {
    const res = withSecurityHeaders(
      new Response("ok", { status: 201, headers: { "X-Frame-Options": "SAMEORIGIN" } }),
    );
    expect(res.status).toBe(201);
    expect(await res.text()).toBe("ok");
    expect(res.headers.get("X-Frame-Options")).toBe("SAMEORIGIN");
    for (const name of Object.keys(SECURITY_HEADERS).filter((h) => h !== "X-Frame-Options")) {
      expect(res.headers.get(name)).toBe(SECURITY_HEADERS[name as keyof typeof SECURITY_HEADERS]);
    }
  });

  it("returns generic error bodies", async () => {
    const res = jsonError(502, "Upstream service unavailable");
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ error: "Upstream service unavailable" });
  });
});
