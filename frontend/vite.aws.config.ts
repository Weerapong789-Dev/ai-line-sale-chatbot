// AWS build — no Cloudflare plugin, outputs a plain Node.js server to dist-aws/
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
  cloudflare: false,
  vite: {
    plugins: [tanstackStartAdaptersPlugin()],
    optimizeDeps: {
      exclude: ["@tanstack/start-client-core", "@tanstack/start-server-core"],
    },
    build: {
      outDir: "dist-aws",
    },
  },
});
