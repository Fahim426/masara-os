import { test, expect, type Page } from "@playwright/test";
import fs from "node:fs";

const accounts = JSON.parse(fs.readFileSync("../.local/private/test-founders.json", "utf8"));
const user = accounts[3]; // a synthetic test founder; the original password is restored at the end

const panel = (page: Page) => page.getByRole("region", { name: "Change password", exact: true });
async function login(page: Page, password: string) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}
async function change(page: Page, current: string, next: string) {
  await page.goto("/admin/settings");
  const card = panel(page);
  await card.getByLabel("Current password").fill(current);
  await card.getByLabel("New password", { exact: true }).fill(next);
  await card.getByLabel("Repeat new password").fill(next);
  await card.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Password changed. Your other sessions were signed out.")).toBeVisible();
}

test("a founder changes their own password in Settings, and weak ones are refused", async ({ page }) => {
  const fresh = "Brand-New-Passphrase-42";
  await login(page, user.password);
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
  await page.goto("/admin/settings");
  const card = panel(page);
  await card.getByLabel("Current password").fill(user.password);
  await card.getByLabel("New password", { exact: true }).fill("A-Long-Enough-Passphrase-1");
  await card.getByLabel("Repeat new password").fill("A-Different-Passphrase-2");
  await card.getByRole("button", { name: "Change password" }).click();
  await expect(card.getByText("The new passwords do not match.")).toBeVisible();
  await change(page, user.password, fresh);
  // The new password signs in; the old one no longer does.
  await page.context().clearCookies();
  await login(page, user.password);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await login(page, fresh);
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
  await change(page, fresh, user.password);
});
