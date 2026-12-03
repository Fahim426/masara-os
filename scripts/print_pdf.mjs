// Prints an HTML file to an A4 PDF with the local Microsoft Edge engine (via Playwright).
// Usage: node print_pdf.mjs <input.html> <output.pdf>. No network, no posting authority.
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
import path from "node:path";
const require = createRequire(path.resolve(import.meta.dirname, "../frontend/package.json"));
const { chromium } = require("playwright");
const [input, output] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  const page = await browser.newPage();
  await page.goto(pathToFileURL(path.resolve(input)).href, { waitUntil: "load" });
  await page.evaluate(() => document.fonts.ready);
  await page.pdf({ path: output, preferCSSPageSize: true, printBackground: true, displayHeaderFooter: false });
} finally {
  await browser.close();
}
