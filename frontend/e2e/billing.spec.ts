import { test, expect, type Locator, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

// Runs against the isolated test schema with empty books (scripts/browser_tests.py wipes them first).
// Workflow: Lead -> Enquiry -> Quotation -> Acceptance -> Project -> Invoice -> Payment -> Accounting -> Reports.
const dir = resolve(process.env.MASARA_SHOTS || "../.local/screenshots", "phase5");
const dir6 = resolve(process.env.MASARA_SHOTS || "../.local/screenshots", "phase6");
mkdirSync(dir, { recursive: true });
mkdirSync(dir6, { recursive: true });
const accounts = JSON.parse(readFileSync("../.local/private/test-founders.json", "utf8"));
const SEAT = 0;
const FOUNDER = 3;

async function login(page: Page, i: number) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address", { exact: true }).fill(accounts[i].email);
  await page.getByLabel("Password", { exact: true }).fill(accounts[i].password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
}
async function shot(page: Page, folder: string, name: string, full = false) {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), { message: name + " viewport overflow" })
    .toBeLessThanOrEqual(0);
  await page.screenshot({ path: resolve(folder, name + ".png"), animations: "disabled", fullPage: full });
}
/** Choose a record in a searchable picker (AsyncSelect) by typing part of its name. */
async function choose(scope: Page | Locator, name: string, text: string) {
  const box = scope.getByRole("combobox", { name, exact: true });
  await box.click();
  await box.fill(text);
  await scope.getByRole("option", { name: text }).first().click();
}
async function pair(page: Page, folder: string, name: string) {
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(250);
    await shot(page, folder, name + "-" + w, false);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}
/** JSON call from inside the signed-in page (used for set-up that is not under test). */
async function call(page: Page, method: string, path: string, body?: unknown) {
  return page.evaluate(
    async ([m, p, b]) => {
      const me = await (await fetch("/api/erp/v1/me")).json();
      const r = await fetch("/api/erp/v1" + p, {
        method: m as string,
        headers: { "Content-Type": "application/json", "X-CSRF-Token": me.csrf, "Idempotency-Key": crypto.randomUUID() },
        body: b ? JSON.stringify(b) : undefined,
      });
      return { status: r.status, body: await r.json().catch(() => ({})) };
    },
    [method, path, body] as const,
  );
}
const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Dubai", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
const toast = (page: Page, text: string | RegExp) => expect(page.locator(".toast").filter({ hasText: text })).toBeVisible();

async function addService(dlg: ReturnType<Page["getByRole"]>, n: number, title: string, rate: string, qty = "1", discount?: { kind: string; value?: string }) {
  if (n > 1) await dlg.getByRole("button", { name: "Add service" }).click();
  const card = dlg.locator(".line-card").nth(n - 1);
  await card.getByLabel(`Service ${n}`, { exact: true }).fill(title);
  await card.getByLabel("Quantity").fill(qty);
  await card.getByLabel("Rate (AED)").fill(rate);
  if (discount) {
    await card.getByRole("combobox", { name: "Discount", exact: true }).selectOption(discount.kind);
    if (discount.value) await card.getByLabel(/^Discount (%|\(AED\))/).fill(discount.value);
  }
}

test("billing workflow from lead to reports, with live previews and permissions", async ({ page }) => {
  test.setTimeout(420000);
  page.setDefaultTimeout(12000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1440, height: 900 });
  const stamp = Date.now();
  const client = "Orchid Studio " + stamp;

  // --- Read-only founder: can prepare a quotation draft, but cannot issue, invoice or take payments.
  await login(page, FOUNDER);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Invoices", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Invoices & payments" })).toBeVisible();
  await expect(page.getByRole("button", { name: "New invoice" })).toHaveCount(0);
  const refused = await call(page, "POST", "/billing/invoices", { client_id: 1, inv_type: "advance", lines: [{ title: "x", rate: "10.00" }] });
  expect(refused.status).toBe(403);
  const refusedPay = await call(page, "POST", "/billing/payments", { client_id: 1, date: today(), amount: "10.00", cash_account_id: 1 });
  expect(refusedPay.status).toBe(403);
  await page.goto("/admin/quotations");
  await expect(page.getByRole("button", { name: "New quotation" })).toBeVisible();
  await expect(page.getByText("Only the finance founder issues")).toBeVisible();

  // --- Finance founder.
  await page.context().clearCookies();
  await login(page, SEAT);
  const lead = await call(page, "POST", "/crm/leads", { name: client, contact: "Mariam Haddad", email: `mariam${stamp}@example.test`, source: "Referral", value: "5000.00" });
  expect(lead.status).toBe(200);
  const enquiry = await call(page, "POST", "/crm/enquiries", { lead_id: lead.body.id, requirement: "Brand identity and launch kit" });
  expect(enquiry.status).toBe(200);

  // Other specs share this schema, so the accounting checks below compare against these starting figures.
  const figures = async () => {
    const r = await call(page, "GET", `/reports/run/revenue-recognition?start=${today().slice(0, 8)}01&end=${today()}&as_of=${today()}`);
    const card = (l: string) => Number(r.body.summary.find((c: { label: string }) => c.label === l).value);
    return { recognized: card("Recognized revenue"), cash: card("Cash inflows"), invoiced: card("New billing") };
  };
  const before = await figures();

  // Company profile: bank details used on documents (synthetic test values).
  await page.goto("/admin/settings");
  await expect(page.getByRole("heading", { name: "Company and document settings" })).toBeVisible();
  await page.getByLabel("Account name").fill("Masara Test Account");
  await page.getByLabel("Bank", { exact: true }).fill("Example Test Bank");
  await page.getByLabel("IBAN").fill("AE070331234567890123456");
  await page.getByLabel("Phone", { exact: true }).fill("+971 4 000 0000");
  await page.getByLabel("Email", { exact: true }).last().fill("hello@example.test");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("Company profile saved")).toBeVisible();
  await pair(page, dir, "company-settings");

  // --- Quotation with live preview: complimentary and percentage discounts.
  await page.goto("/admin/quotations");
  await page.getByRole("button", { name: "New quotation" }).click();
  const q = page.getByRole("dialog", { name: "New quotation" });
  await choose(q, "Lead", client);
  await q.getByLabel("Subject").fill("Brand identity & launch kit");
  await addService(q, 1, "Brand identity design", "2000.00");
  await addService(q, 2, "Social media starter kit", "1000.00", "1", { kind: "complimentary" });
  await addService(q, 3, "Printed collateral", "250.00", "2", { kind: "percent", value: "10" });
  const frame = q.frameLocator("iframe[title='Live document preview']");
  await expect(frame.getByText("Brand identity design")).toBeVisible({ timeout: 20000 });
  await expect(frame.getByText("Complimentary")).toHaveCount(0);
  await expect(frame.getByText("UAE Dirham Two Thousand Four Hundred Fifty Only")).toBeVisible();
  await expect(frame.getByText("Example Test Bank")).toBeVisible();
  await pair(page, dir, "quotation-editor");
  await q.getByRole("button", { name: "Save draft" }).click();
  await toast(page, "Draft saved");

  // Issue, then the issued preview and PDF.
  const detail = page.getByRole("dialog").filter({ hasText: "Draft" }).first();
  await detail.getByRole("button", { name: "Issue quotation" }).click();
  await page.getByRole("dialog", { name: "Issue quotation" }).getByRole("button", { name: "Issue", exact: true }).click();
  await toast(page, "Quotation issued");
  await expect(page.getByRole("dialog").getByText(/MAS-Q-\d{4}-\d{3}/).first()).toBeVisible();
  const href = await page.getByRole("dialog").getByRole("link", { name: "PDF" }).getAttribute("href");
  const pdf = await page.evaluate(async (h) => {
    const r = await fetch(h!);
    const b = new Uint8Array(await r.arrayBuffer());
    return { status: r.status, type: r.headers.get("content-type"), head: String.fromCharCode(...b.slice(0, 5)), size: b.length };
  }, href);
  expect(pdf).toMatchObject({ status: 200, type: "application/pdf", head: "%PDF-" });
  await pair(page, dir, "quotation-issued");

  // Acceptance converts the lead to a client and creates the project.
  await page.getByRole("dialog").getByRole("button", { name: "Mark accepted" }).click();
  const acc = page.getByRole("dialog", { name: /^Accept / });
  await acc.getByLabel("Accepted by").fill("Mariam Haddad");
  await acc.getByLabel("Create a project for this client").check();
  await acc.getByLabel("Project name").fill("Orchid brand launch " + stamp);
  await acc.getByRole("button", { name: "Mark accepted" }).click();
  await toast(page, "Quotation accepted. Project created.");
  await expect(page.getByRole("dialog").getByText("Left to bill")).toBeVisible();

  // --- Advance invoice (customer advance, not revenue), payment, then the final invoice.
  await page.getByRole("dialog").getByRole("button", { name: "Create invoice" }).click();
  const inv = page.getByRole("dialog", { name: "New invoice" });
  await expect(inv.getByRole("combobox", { name: "Quotation", exact: true })).not.toHaveValue("");
  await inv.getByRole("combobox", { name: "Invoice type" }).selectOption("advance");
  await inv.locator(".line-card").first().getByLabel("Service 1", { exact: true }).fill("Advance payment (40%)");
  await inv.locator(".line-card").first().getByLabel("Rate (AED)").fill("800.00");
  await expect(inv.frameLocator("iframe[title='Live document preview']").getByText("Advance payment (40%)")).toBeVisible({ timeout: 20000 });
  await inv.getByRole("button", { name: "Save draft" }).click();
  await toast(page, "Draft saved");
  await page.getByRole("dialog").getByRole("button", { name: "Issue invoice" }).click();
  await page.getByRole("dialog", { name: "Issue invoice" }).getByRole("button", { name: "Issue", exact: true }).click();
  await toast(page, "Invoice issued");
  await expect(page.getByRole("dialog").getByText("AED 800.00").first()).toBeVisible();

  await page.getByRole("dialog").getByRole("button", { name: "Record payment" }).click();
  const pay = page.getByRole("dialog", { name: "Record customer payment" });
  await expect(pay.getByLabel("Amount received (AED)")).toHaveValue("800.00");
  await pay.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByRole("dialog", { name: "Record customer payment" })).toBeHidden();

  // Final invoice reuses the quotation's services and applies the customer advance.
  await page.goto("/admin/quotations?status=accepted");
  await page.getByRole("button", { name: /MAS-Q-/ }).first().click();
  await page.getByRole("dialog").getByRole("button", { name: "Create invoice" }).click();
  const fin = page.getByRole("dialog", { name: "New invoice" });
  await fin.getByRole("combobox", { name: "Invoice type" }).selectOption("final");
  await expect(fin.locator(".line-card")).toHaveCount(3, { timeout: 15000 });
  await fin.getByLabel("Apply customer advance (AED)").fill("800.00");
  await expect(fin.frameLocator("iframe[title='Live document preview']").getByText("Brand identity design")).toBeVisible({ timeout: 20000 });
  await fin.getByRole("button", { name: "Save draft" }).click();
  await toast(page, "Draft saved");
  await page.getByRole("dialog").getByRole("button", { name: "Issue invoice" }).click();
  await page.getByRole("dialog", { name: "Issue invoice" }).getByRole("button", { name: "Issue", exact: true }).click();
  await toast(page, "Invoice issued");
  await expect(page.getByRole("dialog").getByText("AED 1,650.00").first()).toBeVisible();
  await pair(page, dir, "invoice-issued");

  await page.getByRole("dialog").getByRole("button", { name: "Record payment" }).click();
  const pay2 = page.getByRole("dialog", { name: "Record customer payment" });
  await expect(pay2.getByLabel("Amount received (AED)")).toHaveValue("1650.00");
  await pay2.getByRole("button", { name: "Record payment" }).click();
  await expect(page.getByRole("dialog", { name: "Record customer payment" })).toBeHidden();
  await pair(page, dir, "payments");

  // Invoices are settled; the list reflects it.
  await page.goto("/admin/invoices");
  await expect(page.getByRole("row", { name: /MAS-INV-.*Paid/ })).toHaveCount(2);
  await expect(page.locator(".kpi").filter({ hasText: "Outstanding" }).getByText("AED 0.00")).toBeVisible();

  // --- Accounting reflects the documents (advance is a liability, then revenue at the final invoice).
  await page.goto("/admin/reports?report=revenue-recognition");
  await expect(page.getByRole("heading", { name: /Invoiced, recognized revenue and cash/ })).toBeVisible();
  await expect(page.locator(".kpi").filter({ hasText: "Recognized revenue" })).toBeVisible({ timeout: 20000 });
  // New billing: 800 advance + 1,650 due on the final (2,450 restated less the applied advance) = the 2,450 quotation,
  // counted once (audit H13); revenue only at the final invoice; cash 800 + 1,650.
  const after = await figures();
  expect(+(after.invoiced - before.invoiced).toFixed(2)).toBe(2450);
  expect(+(after.recognized - before.recognized).toFixed(2)).toBe(2450);
  expect(+(after.cash - before.cash).toFixed(2)).toBe(2450);
  await pair(page, dir6, "report-revenue-recognition");
  for (const f of ["csv", "xlsx", "pdf"]) {
    const link = page.getByRole("link", { name: f === "xlsx" ? "Excel" : f.toUpperCase(), exact: true });
    const target = await link.getAttribute("href");
    const res = await page.evaluate(async (h) => {
      const r = await fetch(h!);
      return { status: r.status, disposition: r.headers.get("content-disposition") };
    }, target);
    expect(res.status).toBe(200);
    expect(res.disposition).toContain("attachment");
  }
  await page.goto("/admin/reports?report=outstanding-invoices");
  await expect(page.getByRole("heading", { name: /Outstanding invoices/ })).toBeVisible();
  await shot(page, dir6, "report-outstanding-1440");
  await page.goto("/admin/reports?report=pipeline-to-cash");
  await expect(page.getByRole("heading", { name: "Pipeline to cash" })).toBeVisible();
  await page.goto("/admin/reports?report=profit-and-loss");
  await expect(page.locator(".kpi").first()).toBeVisible();
  await pair(page, dir6, "report-profit-and-loss");
  await page.goto("/admin/reports?report=timeline");
  await page.getByRole("combobox", { name: "Show timeline for" }).selectOption("project_id");
  await choose(page, "Project", "Orchid brand launch " + stamp);
  await expect(page.getByRole("list", { name: "Timeline" }).getByText(/MAS-INV-/).first()).toBeVisible({ timeout: 15000 });
  await pair(page, dir6, "timeline");

  // --- Central Documents index lists the issued documents and links back to their pages.
  await page.goto("/admin/documents");
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
  await page.getByRole("searchbox", { name: "Search documents" }).fill("MAS-INV");
  await expect(page.getByRole("link", { name: /MAS-INV-/ }).first()).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("link", { name: client }).first()).toBeVisible();
  const file = await page.request.get((await page.getByRole("link", { name: /Download MAS-INV-/ }).first().getAttribute("href"))!);
  expect(file.status()).toBe(200);
  expect(file.headers()["content-type"]).toBe("application/pdf");
  await page.getByRole("button", { name: /^Quotes & invoices/ }).click();
  await expect(page.getByRole("button", { name: /^Quotes & invoices/ })).toHaveAttribute("aria-pressed", "true");
  await pair(page, dir6, "documents");
  // On a phone every document is a card whose Download button stays inside the screen.
  await page.setViewportSize({ width: 390, height: 844 });
  const phoneDownload = page.getByRole("link", { name: /Download MAS-INV-/ }).first();
  await expect(phoneDownload).toBeVisible();
  const box = (await phoneDownload.boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1440, height: 900 });

  // --- Dashboard, search and notifications read the same records.
  await page.goto("/admin/dashboard");
  await expect(page.getByRole("region", { name: "Quotations and invoices" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Quotations and invoices" }).getByText("Invoiced this month")).toBeVisible();
  await pair(page, dir6, "dashboard");
  await page.getByRole("button", { name: /Search workspace/ }).click();
  await page.getByRole("combobox", { name: "Search workspace" }).fill("MAS-INV");
  await expect(page.getByRole("option", { name: /MAS-INV-/ }).first()).toBeVisible({ timeout: 10000 });
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("menuitem", { name: "New invoice" })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: "Record customer payment" })).toBeVisible();
  await page.keyboard.press("Escape");

  // A credit note reduces what was invoiced; the customer credit can then be refunded.
  await page.goto("/admin/invoices");
  await page.getByRole("button", { name: /MAS-INV-/ }).first().click();
  await expect(page.getByRole("dialog").getByRole("button", { name: "Credit note" })).toHaveCount(0); // paid in full: nothing outstanding to credit against
  expect(errors).toEqual([]);
});
