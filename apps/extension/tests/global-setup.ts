import { execFileSync } from "node:child_process";
import path from "node:path";

/** Build the test variant: it may call the mock API on 127.0.0.1 (any port). */
export default function globalSetup(): void {
  execFileSync(process.execPath, [path.join(__dirname, "..", "scripts", "build.mjs")], {
    env: { ...process.env, OUT_DIR: "dist-test", PORTAL_ORIGINS: "http://127.0.0.1" },
    stdio: "inherit",
  });
}
