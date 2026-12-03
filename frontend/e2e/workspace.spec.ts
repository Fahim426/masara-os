import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const dir = path.resolve(process.env.MASARA_SHOTS || "../.local/screenshots", "phase2/regression");
fs.mkdirSync(dir, { recursive: true });
const accounts = JSON.parse(
  fs.readFileSync("../.local/private/test-founders.json", "utf8"),
);
async function login(page: Page, index: number) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address").fill(accounts[index].email);
  await page.getByLabel("Password", { exact: true }).fill(accounts[index].password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
}
const noOverflow = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);

for (const [index, device] of ["desktop", "tablet", "mobile"].entries()) {
  test(device + " login and dashboard", async ({ page }) => {
    const width = [1440, 820, 390][index];
    await page.setViewportSize({ width, height: [900, 1100, 844][index] });
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/admin/dashboard");
    await expect(page).toHaveURL(/\/admin\/login$/);
    await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
    if (index < 2)
      await page.locator(".cover img").evaluate((img: HTMLImageElement) => img.decode());
    await page.screenshot({ path: path.join(dir, "login-" + device + ".png"), fullPage: true });
    await login(page, index);
    // Real name, live CRM figures and live ledger finance (Phase 4 retired the demo figures).
    await expect(page.getByText(new RegExp(", " + accounts[index].email.split("@")[0], "i"))).toBeVisible();
    await expect(page.getByText("Demo data")).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Financial performance" }).getByText("Live")).toBeVisible();
    await expect(page.getByText("Live").first()).toBeVisible();
    // Empty test books draw flat zero curves, so check the chart surface rather than a curve's height.
    await expect(page.locator(".chart .recharts-surface").first()).toBeVisible();
    expect(await noOverflow(page)).toBe(true);
    await page.screenshot({ path: path.join(dir, "dashboard-" + device + ".png"), fullPage: true });
    await page.getByLabel("Show data table").click();
    await expect(page.getByRole("columnheader", { name: "Revenue · AED" })).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test("sidebar, search, documents module, notifications, theme and logout", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page, 3);
  const nav = page.getByRole("navigation", { name: "Main navigation" });
  // Unapproved modules from the design reference are absent.
  for (const banned of ["Procurement", "Inventory", "HR & Payroll"])
    await expect(nav.getByText(banned)).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "Subscriptions & Renewals" })).toBeVisible();
  // Collapse to compact rail and back; preference persists across reload.
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await expect(nav.getByRole("link", { name: "CRM & Sales" })).toHaveAttribute("title", "CRM & Sales");
  await page.reload();
  await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  // Keyboard search palette.
  await page.keyboard.press("Control+k");
  const box = page.getByRole("combobox", { name: "Search workspace" });
  await box.fill("subscriptions");
  await box.press("Enter");
  await expect(page).toHaveURL(/\/admin\/subscriptions$/);
  await expect(page.getByRole("heading", { name: "Subscriptions & Renewals" })).toBeVisible();
  await expect(page.getByText(/Costs here are estimates, not transactions/)).toBeVisible();
  // The central Documents module is live and searchable.
  await nav.getByRole("link", { name: "Documents" }).click();
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
  await expect(page.getByRole("searchbox", { name: "Search documents" })).toBeVisible();
  await expect(page.getByText(/Planned module/)).toHaveCount(0);
  // Create menu: quotations are live for every founder; invoicing actions are finance-founder only.
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("menuitem", { name: /New quotation/ })).not.toHaveAttribute("aria-disabled", "true");
  await expect(page.getByRole("menuitem", { name: /New invoice/ })).toHaveCount(0);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /^Notifications/ }).click();
  await expect(page.getByRole("dialog").getByText(/never sent outside MASARA OS/)).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.goto("/admin/dashboard");
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
  await page.screenshot({ path: path.join(dir, "dashboard-dark.png"), fullPage: true });
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/admin\/login$/);
  await page.goto("/admin/crm");
  await expect(page).toHaveURL(/\/admin\/login$/);
});

test("mobile navigation drawer", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, 2);
  await page.getByRole("button", { name: "Open navigation" }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("link", { name: "CRM & Sales" })).toBeVisible();
  await drawer.getByRole("link", { name: "Pipeline" }).click();
  await expect(page).toHaveURL(/view=pipeline/);
  await expect(page.getByRole("region", { name: "Sales pipeline board" })).toBeVisible();
  expect(await noOverflow(page)).toBe(true);
});
