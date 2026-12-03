// Prints an HTML file to an A4 PDF with a Chromium engine through Playwright. No network, no posting authority.
// Usage: node print_pdf.mjs <input.html> <output.pdf>
//
// Browser selection (first match wins):
//   MASARA_PDF_BROWSER_PATH  absolute path to a Chromium, Chrome or Edge executable
//   MASARA_PDF_CHANNEL       Playwright channel, for example "msedge" or "chrome"
//   Windows default          the installed Microsoft Edge
//   Linux / macOS default    Playwright's own Chromium (`npx playwright-core install chromium`, free)
// MASARA_PDF_NO_SANDBOX=1 adds --no-sandbox for containers that cannot create a sandbox.
// MASARA_PDF_DRY_RUN=1 prints the launch options as JSON and exits (used by tests).
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import { existsSync } from "node:fs";
import path from "node:path";

export function launchOptions(env = process.env, platform = env.MASARA_PDF_PLATFORM || process.platform) {
  const options = { headless: true, args: [] };
  if (env.MASARA_PDF_BROWSER_PATH) options.executablePath = env.MASARA_PDF_BROWSER_PATH;
  else if (env.MASARA_PDF_CHANNEL) options.channel = env.MASARA_PDF_CHANNEL;
  else if (platform === "win32") options.channel = "msedge";
  if (env.MASARA_PDF_NO_SANDBOX === "1") options.args.push("--no-sandbox");
  return options;
}

const [input, output] = process.argv.slice(2);
if (process.env.MASARA_PDF_DRY_RUN === "1") {
  console.log(JSON.stringify(launchOptions()));
  process.exit(0);
}

const here = import.meta.dirname;
const bases = [path.resolve(here, "../tools/pdf/package.json"), path.resolve(here, "../frontend/package.json")];
let chromium;
for (const base of bases) {
  if (!existsSync(path.dirname(base) + "/node_modules")) continue;
  const require = createRequire(base);
  for (const name of ["playwright", "playwright-core"]) {
    try {
      ({ chromium } = require(name));
      break;
    } catch {
      /* try the next package */
    }
  }
  if (chromium) break;
}
if (!chromium) {
  console.error("Playwright is not installed. Run `npm ci` in tools/pdf (production) or frontend (development).");
  process.exit(2);
}
const browser = await chromium.launch(launchOptions());
try {
  const page = await browser.newPage();
  await page.goto(pathToFileURL(path.resolve(input)).href, { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  await page.pdf({ path: output, preferCSSPageSize: true, printBackground: true, displayHeaderFooter: false });
} finally {
  await browser.close();
}
