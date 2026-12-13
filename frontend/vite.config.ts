// @lovable.dev/vite-tanstack-config already includes the following — do NOT add them manually
// or the app will break with duplicate plugins:
//   - tanstackStart, viteReact, tailwindcss, tsConfigPaths, cloudflare (build-only),
//     componentTagger (dev-only), VITE_* env injection, @ path alias, React/TanStack dedupe,
//     error logger plugins, and sandbox detection (port/host/strictPort).
// You can pass additional config via defineConfig({ vite: { ... } }) if needed.
import { defineConfig } from "@lovable.dev/vite-tanstack-config";
import type { Plugin } from "vite";
import path from "path";

function tanstackStartAdaptersPlugin(): Plugin {
  return {
    name: "resolve-tanstack-start-adapters",
    enforce: "pre",
    resolveId(id, importer) {
      if (id === "#tanstack-start-plugin-adapters" && importer) {
        const pkg = importer.includes("start-client-core")
          ? "@tanstack/start-client-core"
          : "@tanstack/start-server-core";
        return path.resolve(`node_modules/${pkg}/dist/esm/fake-entries/plugin-adapters.js`);
      }
      if (id === "#tanstack-start-entry" && importer) {
        const pkg = importer.includes("start-client-core")
          ? "@tanstack/start-client-core"
          : "@tanstack/start-server-core";
        return path.resolve(`node_modules/${pkg}/dist/esm/fake-entries/start.js`);
      }
      if (id === "#tanstack-router-entry" && importer) {
        const pkg = importer.includes("start-client-core")
          ? "@tanstack/start-client-core"
          : "@tanstack/start-server-core";
        return path.resolve(`node_modules/${pkg}/dist/esm/fake-entries/router.js`);
      }
    },
  };
}

export default defineConfig({
  vite: {
    plugins: [tanstackStartAdaptersPlugin()],
    optimizeDeps: {
      exclude: ["@tanstack/start-client-core", "@tanstack/start-server-core"],
    },
    server: {
      proxy: {
        "/dashboard-data": {
          target: "http://127.0.0.1:3000",
          changeOrigin: true,
          secure: false,
        },
        "/bot-controls": {
          target: "http://127.0.0.1:3000",
          changeOrigin: true,
          secure: false,
        },
      },
    },
  },
});
