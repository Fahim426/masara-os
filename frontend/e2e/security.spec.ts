import { test, expect, type Page } from "@playwright/test";
import crypto from "node:crypto";
import fs from "node:fs";

const accounts = JSON.parse(fs.readFileSync("../.local/private/test-founders.json", "utf8"));
const user = accounts[3]; // a synthetic, read-only test founder; two-factor is turned off again at the end

function totp(base32: string, offset = 0) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const c of base32.replace(/\s|=/g, "")) bits += alphabet.indexOf(c).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g)!.map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000) + offset));
  const mac = crypto.createHmac("sha1", key).update(counter).digest();
  const o = mac[mac.length - 1] & 15;
  return String((mac.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

async function passwordStep(page: Page) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address").fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(user.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("a founder enrols two-factor, signs in with a code, and turns it off", async ({ page }) => {
  await passwordStep(page);
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
  await page.goto("/admin/settings");
  const card = page.getByRole("region", { name: "Two-factor authentication", exact: true });
  await card.getByRole("button", { name: "Set up two-factor" }).click();
  const secret = await card.getByLabel("Setup key").inputValue();
  await card.getByLabel("Code from the app").fill(totp(secret));
  await card.getByRole("button", { name: "Turn on" }).click();
  await expect(card.getByText("Save these recovery codes now.")).toBeVisible();
  await expect(card.getByText(/Two-factor authentication is on\. 8 unused/)).toBeVisible();

  // Password alone no longer opens the workspace; the code step does.
  await page.context().clearCookies();
  await passwordStep(page);
  await expect(page.getByLabel("Authenticator code")).toBeVisible();
  await page.getByLabel("Authenticator code").fill(totp(secret, 1));
  await page.getByRole("button", { name: "Verify" }).click();
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();

  await page.goto("/admin/settings");
  await card.getByRole("button", { name: "Turn off" }).click();
  await expect(card.getByText("Two-factor authentication is off.")).toBeVisible();
});

test("every founder sees the founder reimbursement balances", async ({ page }) => {
  await passwordStep(page);
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
  await page.goto("/admin/accounts?view=requests");
  const panel = page.getByRole("region", { name: "Founder reimbursements", exact: true });
  await expect(panel.getByRole("columnheader", { name: "Owed (AED)" })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Reimburse" })).toHaveCount(0); // read-only founder
});
