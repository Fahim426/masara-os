import { defineConfig } from "@playwright/test";

// Edge on Windows; Playwright's bundled Chromium elsewhere. MASARA_BROWSER_CHANNEL overrides (for example "chrome").
const channel = process.env.MASARA_BROWSER_CHANNEL || (process.platform === "win32" ? "msedge" : undefined);

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  retries: 0,
  use: {
    baseURL: "https://127.0.0.1:8444",
    ignoreHTTPSErrors: true,
    ...(channel ? { channel } : {}),
    headless: true,
  },
});
