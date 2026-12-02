import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  retries: 0,
  use: {
    baseURL: "https://127.0.0.1:8444",
    ignoreHTTPSErrors: true,
    channel: "msedge",
    headless: true,
  },
});
