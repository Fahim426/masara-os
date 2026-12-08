// Cross-platform launcher for `npm run e2e`: picks the virtualenv's Python on Windows, macOS and Linux.
// Arguments after `--` reach the runner, for example `npm run e2e -- crm.spec`.
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const python =
  process.env.MASARA_PYTHON ||
  path.join(root, ".venv", process.platform === "win32" ? "Scripts/python.exe" : "bin/python");
if (!existsSync(python)) {
  console.error(`Python not found at ${python}. Install the locked dependencies using README.md first.`);
  process.exit(1);
}
const run = spawnSync(python, [path.join(root, "scripts", "browser_tests.py"), ...process.argv.slice(2)], {
  stdio: "inherit",
});
process.exit(run.status ?? 1);
