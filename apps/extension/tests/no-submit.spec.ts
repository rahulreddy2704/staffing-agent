import { readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

import { expect, test } from "@playwright/test";

/**
 * Rule 15: nothing submits on a third-party site without a human click. The extension has no
 * code that could: no form submit calls, no synthetic clicks, no submit events, no Enter keys.
 */
const FORBIDDEN: [string, RegExp][] = [
  ["form.submit()", /\.submit\s*\(/],
  ["requestSubmit()", /requestSubmit/],
  ["element.click()", /\.click\s*\(\s*\)/],
  ["a submit event", /new\s+(Submit)?Event\s*\(\s*["']submit["']/],
  ["a synthetic key press", /new\s+KeyboardEvent/],
  ["a synthetic mouse click", /new\s+(Mouse|Pointer)Event\s*\(\s*["'](click|mousedown|mouseup|pointerdown|pointerup)["']/],
  ["dispatching a click", /dispatchEvent\([^)]*click/],
];

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    return statSync(full).isDirectory() ? files(full) : /\.(ts|js)$/.test(name) ? [full] : [];
  });
}

for (const folder of ["src", "dist-test"]) {
  test(`no auto-submit code in ${folder}/`, () => {
    const root = path.join(__dirname, "..", folder);
    const found: string[] = [];
    for (const file of files(root)) {
      const text = readFileSync(file, "utf-8");
      for (const [what, pattern] of FORBIDDEN) {
        if (pattern.test(text)) found.push(`${path.relative(root, file)}: ${what}`);
      }
    }
    expect(found).toEqual([]);
  });
}
