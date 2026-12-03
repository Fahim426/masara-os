import { test, expect, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const dir = resolve(process.env.MASARA_SHOTS || "../.local/screenshots", "phase2");
async function capture(page: Page, name: string, full = false) {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), {
      message: name + " viewport overflow",
    })
    .toBeLessThanOrEqual(0);
  await page.screenshot({ path: resolve(dir, name + ".png"), animations: "disabled", fullPage: full });
}
const accounts = JSON.parse(readFileSync("../.local/private/test-founders.json", "utf8"));
async function login(page: Page, i = 1) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address").fill(accounts[i].email);
  await page.getByLabel("Password", { exact: true }).fill(accounts[i].password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
}

test("dashboard captures at target sizes, both themes and sidebar modes", async ({ page }) => {
  test.setTimeout(120000);
  await login(page);
  await expect(page.locator(".kpi").first()).toBeVisible();
  for (const [w, h] of [
    [1366, 768],
    [1440, 900],
    [1920, 1080],
    [820, 1100],
    [390, 844],
  ]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(150);
    await capture(page, "dashboard-" + w, w < 800);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Collapse sidebar" }).click();
  await capture(page, "sidebar-collapsed-1440");
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  await capture(page, "sidebar-expanded-1440");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await capture(page, "dashboard-dark-1440");
  await page.setViewportSize({ width: 390, height: 844 });
  await capture(page, "dashboard-dark-390", true);
  await page.getByRole("button", { name: "Switch to light theme" }).click();
});

test("CRM lifecycle: lead → founder → enquiry → meeting → follow-up → stage → client → timeline", async ({ page }) => {
  test.setTimeout(150000);
  page.setDefaultTimeout(8000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1440, height: 900 });
  await login(page);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const field = (name: string) => page.getByLabel(name, { exact: true });
  const stamp = Date.now();
  const name = "Juniper Design (sample " + stamp + ")";
  // full: true / false, or "page" (default) to capture full pages only on mobile. Dialogs use false.
  async function pair(shot: string, full: boolean | "page" = "page") {
    for (const [w, h] of [
      [1440, 900],
      [390, 844],
    ]) {
      await page.setViewportSize({ width: w, height: h });
      await page.waitForTimeout(120);
      await capture(page, shot + "-" + w, full === "page" ? w < 800 : full);
    }
    await page.setViewportSize({ width: 1440, height: 900 });
  }
  // CRM overview with metric cards.
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "CRM & Sales" }).click();
  await expect(page.getByRole("heading", { name: "Lead ownership" })).toBeVisible();
  await pair("crm-overview", true);
  // Quick-create from the global Create menu with only essential fields.
  const started = Date.now();
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("menuitem", { name: "New lead" }).click();
  await expect(page.getByRole("dialog", { name: "New lead" })).toBeVisible();
  await pair("lead-form", false);
  await field("Company or individual").fill(name);
  await field("Assigned founder").selectOption({ label: "Leila" });
  await field("Opportunity value (AED)").fill("16500");
  await page.getByText("Contact details & dates").click();
  await field("Contact person").fill("Dana Reed");
  await field("Email").fill("dana." + stamp + "@juniper.example");
  await field("Phone with country code").fill("+971 50 " + String(stamp).slice(-7));
  await button("Save").click();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  expect(Date.now() - started).toBeLessThan(60000);
  await expect(page.getByText("Owner: Leila")).toBeVisible();
  // Reassign to another founder: recorded as its own timeline event.
  await button("Edit lead").click();
  const owner = field("Assigned founder");
  const other = (await owner.locator("option").allTextContents()).find((t) => t.trim() && t !== "Leila")!;
  await owner.selectOption({ label: other });
  await button("Save").click();
  await expect(page.getByText("Owner: " + other)).toBeVisible();
  // Duplicate detection warns before a second create.
  await page.getByRole("button", { name: "Create" }).click();
  await page.getByRole("menuitem", { name: "New lead" }).click();
  await field("Company or individual").fill(name);
  await expect(page.getByText("Possible duplicate leads")).toBeVisible();
  await button("Cancel").click();
  // Enquiry.
  await button("New enquiry").click();
  await field("Service requirement").fill("Discovery and process review");
  await button("Save").click();
  await expect(button("Discovery and process review")).toBeVisible();
  await button("Discovery and process review").click();
  await field("Enquiry status").selectOption("In progress");
  await button("Save").click();
  await expect(page.locator(".contact-list .status", { hasText: "In progress" })).toBeVisible();
  // Meeting with decision and action item creates a follow-up.
  await button("Record meeting").click();
  await field("Meeting time (Dubai)").fill("2026-12-04T10:30");
  await field("Participants").fill("Design team");
  await field("Discussion summary").fill("Reviewed the discovery scope");
  await field("Decisions").fill("Proceed with a pilot");
  await field("Action items").fill("Send the revised outline");
  await field("Action deadline").fill("2026-12-07");
  await button("Save").click();
  await expect(page.getByText("Decisions: Proceed with a pilot")).toBeVisible();
  await expect(page.locator(".follow-list").getByText("Send the revised outline")).toBeVisible();
  // Separate follow-up.
  await button("Schedule follow-up").click();
  await field("Follow-up subject").fill("Call Dana about pilot dates");
  await field("Due date").fill("2026-12-10");
  await button("Save").click();
  await expect(page.locator(".follow-list").getByText("Call Dana about pilot dates")).toBeVisible();
  // Pipeline: drag to Contacted, keyboard move to Qualified.
  await page.getByRole("link", { name: "Pipeline", exact: true }).first().click();
  await field("Search records").fill(name);
  const board = page.getByRole("region", { name: "Sales pipeline board" });
  const card = board.locator("article").filter({ hasText: name });
  await expect(card).toBeVisible();
  await pair("pipeline");
  const contacted = board.getByRole("region", { name: "Contacted stage" });
  await card.dragTo(contacted);
  await expect(contacted.locator("article").filter({ hasText: name })).toBeVisible();
  await expect(page.getByText(name + " moved to Contacted.")).toBeVisible();
  await page.getByRole("button", { name: "Move " + name + " to stage" }).click();
  await page.getByRole("menuitem", { name: "Move to Qualified" }).click();
  await expect(board.getByRole("region", { name: "Qualified stage" }).locator("article").filter({ hasText: name })).toBeVisible();
  // Convert from the profile.
  await board.getByRole("link", { name }).click();
  await expect(page.getByText("Contacted → Qualified", { exact: true })).toBeVisible();
  await button("Convert lead").click();
  await button("Confirm conversion").click();
  await expect(page).toHaveURL(/client=\d+/);
  // Persistence across a full page refresh.
  await page.reload();
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await expect(page.getByText("Converted to client").first()).toBeVisible();
  await expect(page.getByText("Decisions: Proceed with a pilot")).toBeVisible();
  await expect(page.getByText("Dana Reed")).toBeVisible();
  for (const label of ["Lead created", "Ownership changed", "Enquiry received", "Meeting recorded", "Follow-up scheduled", "Stage changed"])
    await expect(page.locator(".timeline").getByText(label).first()).toBeVisible();
  await pair("client-profile", true);
  await page.getByRole("group", { name: "Filter timeline" }).getByRole("button", { name: "Stage" }).click();
  await capture(page, "client-timeline-1440");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await capture(page, "client-profile-dark-1440", true);
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  // Dashboard reflects the new activity without synthetic CRM numbers.
  await page.goto("/admin/dashboard");
  await expect(page.locator(".feed").getByText("Converted to client").first()).toBeVisible();
  // Leads list view and export link.
  await page.goto("/admin/crm?view=leads&stage=Won");
  await expect(page.getByRole("link", { name: new RegExp("Juniper Design \\(sample " + stamp) })).toBeVisible();
  const csv = await page.request.get("/api/erp/v1/crm/leads.csv?stage=Won");
  expect(await csv.text()).toContain(name);
  expect(errors).toEqual([]);
});
