// Unit-test config — deliberately independent of vite.config.ts so tests don't
// load the TanStack Start / Cloudflare build plugins.
import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: { "@": path.resolve(__dirname, "src") },
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
