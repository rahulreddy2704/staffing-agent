// Builds the unpacked extension into dist/ (or OUT_DIR).
//
//   PORTAL_ORIGINS  StaffPilot portals the extension may talk to, comma-separated
//                   (default http://localhost:3000). They become host_permissions and
//                   externally_connectable, and nothing else is reachable.
//   OUT_DIR         Output directory (default dist). Tests build into dist-test.

import { copyFile, mkdir, rm, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { build } from "esbuild";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const outDir = path.resolve(root, process.env.OUT_DIR ?? "dist");
const origins = (process.env.PORTAL_ORIGINS ?? "http://localhost:3000")
  .split(",")
  .map((value) => value.trim().replace(/\/+$/, ""))
  .filter(Boolean);

for (const origin of origins) {
  const parsed = new URL(origin);
  if (!["http:", "https:"].includes(parsed.protocol) || parsed.origin !== origin) {
    throw new Error(`PORTAL_ORIGINS: ${origin} must be an origin like https://app.example.com`);
  }
}

// Match patterns can't carry a port: http://localhost:3000 becomes http://localhost/*.
const patterns = [...new Set(origins.map((origin) => `${new URL(origin).protocol}//${new URL(origin).hostname}/*`))];

const manifest = {
  manifest_version: 3,
  name: "StaffPilot Apply Assistant",
  version: "0.1.0",
  description: "Fills job application forms with a consultant prepared in StaffPilot and attaches their resume. You always submit.",
  permissions: ["storage"],
  host_permissions: patterns,
  background: { service_worker: "background.js", type: "module" },
  action: { default_title: "StaffPilot", default_popup: "popup.html" },
  content_scripts: [
    {
      matches: ["https://www.dice.com/*", "https://boards.greenhouse.io/*", "https://job-boards.greenhouse.io/*"],
      js: ["content.js"],
      run_at: "document_idle",
    },
  ],
  externally_connectable: { matches: patterns },
};

await rm(outDir, { recursive: true, force: true });
await mkdir(outDir, { recursive: true });
const common = {
  bundle: true,
  target: "chrome120",
  logLevel: "warning",
  define: { __PORTAL_ORIGINS__: JSON.stringify(origins) },
};
await build({ ...common, entryPoints: [path.join(root, "src/background/index.ts")], outfile: path.join(outDir, "background.js"), format: "esm" });
await build({ ...common, entryPoints: [path.join(root, "src/content/index.ts")], outfile: path.join(outDir, "content.js"), format: "iife" });
await build({ ...common, entryPoints: [path.join(root, "src/popup/popup.ts")], outfile: path.join(outDir, "popup.js"), format: "esm" });
await copyFile(path.join(root, "src/popup/popup.html"), path.join(outDir, "popup.html"));
await copyFile(path.join(root, "src/popup/popup.css"), path.join(outDir, "popup.css"));
await writeFile(path.join(outDir, "manifest.json"), `${JSON.stringify(manifest, null, 2)}\n`);

console.log(`Built ${path.relative(root, outDir)} for ${origins.join(", ")}`);
