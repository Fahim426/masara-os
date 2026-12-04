import { test, expect, type Locator, type Page } from "@playwright/test";
import { mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

// Runs against the isolated test schema. scripts/browser_tests.py empties the test books first,
// so transaction numbers and the worked AED figures below are deterministic.
const dir = resolve(process.env.MASARA_SHOTS || "../.local/screenshots", "phase4");
mkdirSync(dir, { recursive: true });
const accounts = JSON.parse(readFileSync("../.local/private/test-founders.json", "utf8"));
const SEAT = 0; // designated finance founder in the test fixtures
const FOUNDER = 3; // read-only founder

async function login(page: Page, i: number) {
  await page.goto("/admin/login");
  await page.getByLabel("Email address", { exact: true }).fill(accounts[i].email);
  await page.getByLabel("Password", { exact: true }).fill(accounts[i].password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Business overview" })).toBeVisible();
}
async function capture(page: Page, name: string, full = false) {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth - innerWidth), { message: name + " viewport overflow" })
    .toBeLessThanOrEqual(0);
  await page.screenshot({ path: resolve(dir, name + ".png"), animations: "disabled", fullPage: full });
}
async function pair(page: Page, shot: string, full: boolean | "page" = "page") {
  for (const [w, h] of [
    [1440, 900],
    [390, 844],
  ]) {
    await page.setViewportSize({ width: w, height: h });
    await page.waitForTimeout(200);
    await capture(page, shot + "-" + w, full === "page" ? w < 800 : full);
  }
  await page.setViewportSize({ width: 1440, height: 900 });
}
/** Select the option whose text contains `text` (labels carry live balances). */
async function pick(select: Locator, text: string) {
  const value = await select.locator("option", { hasText: text }).first().getAttribute("value");
  await select.selectOption(value!);
}
const today = () =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Dubai", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());

async function record(page: Page, kind: string) {
  await page.getByRole("button", { name: "Record transaction" }).click();
  await page.getByRole("menuitem", { name: kind, exact: true }).click();
}
// Messages render in the page toast; while a dialog is open it is visually shown but aria-hidden.
const toast = (page: Page, text: string | RegExp) => expect(page.locator(".toast").filter({ hasText: text })).toBeVisible();

test("finance founder: post, reverse, approve requests, reconcile and report in AED", async ({ page }) => {
  test.setTimeout(300000);
  page.setDefaultTimeout(10000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1440, height: 900 });
  const stamp = Date.now();
  const d = today();

  // --- Read-only founder: no posting controls, server refuses writes, can submit a request.
  await login(page, FOUNDER);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Finance", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finance", exact: true })).toBeVisible();
  await expect(page.getByText("Your access is read-only")).toBeVisible();
  await expect(page.getByRole("button", { name: "Record transaction" })).toHaveCount(0);
  await expect(page.getByText("No financial transactions are posted yet")).toBeVisible();
  const refused = await page.evaluate(async () => {
    const me = await (await fetch("/api/erp/v1/me")).json();
    const r = await fetch("/api/erp/v1/finance/transactions/income", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": me.csrf, "Idempotency-Key": crypto.randomUUID() },
      body: JSON.stringify({ date: "2026-12-01", amount: "10.00", description: "Not allowed", treatment: "received" }),
    });
    return r.status;
  });
  expect(refused).toBe(403);
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("menuitem", { name: "Record transaction" })).toHaveCount(0);
  await page.getByRole("menuitem", { name: "Submit expense" }).click();
  const req = page.getByRole("dialog", { name: "New expense request" });
  await expect(req).toBeVisible();
  await req.getByLabel("What was it for?", { exact: true }).fill("Design tool seat " + stamp);
  await req.getByLabel("Amount (AED)", { exact: true }).fill("120");
  await req.getByRole("combobox", { name: "Category", exact: true }).selectOption({ label: "Software subscriptions" });
  await req.getByRole("combobox", { name: "Who paid?", exact: true }).selectOption({ label: "I paid personally" });
  await req.getByLabel("Supplier", { exact: true }).fill("Figbox");
  await req.getByLabel("No receipt? Explain", { exact: true }).fill("Card statement only; vendor invoice requested");
  await pair(page, "expense-request-form", false);
  await req.getByRole("button", { name: "Submit to finance" }).click();
  const mine = page.getByRole("dialog", { name: "Design tool seat " + stamp });
  await expect(mine.getByText("Awaiting finance")).toBeVisible();
  await expect(mine.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await mine.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Account menu" }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/admin\/login$/);

  // --- Finance founder.
  await login(page, SEAT);
  await expect(page.getByRole("region", { name: "Pending approvals" }).getByText("awaiting a decision")).toBeVisible();
  await page.goto("/admin/accounts");
  await expect(page.getByText("You hold the finance designation")).toBeVisible();
  await pair(page, "finance-empty");

  // 1. Income received into the operating bank: Dr 1010 / Cr 4000 AED 5,000.
  await record(page, "Income");
  let form = page.getByRole("dialog", { name: "Record income" });
  await form.getByLabel("Amount (AED)", { exact: true }).fill("5000");
  await form.getByLabel("Description", { exact: true }).fill("Website retainer " + stamp);
  await form.getByLabel("Reference", { exact: true }).fill("INV-" + stamp);
  await pair(page, "income-form", false);
  await form.getByRole("button", { name: "Post", exact: true }).click();
  await toast(page, "Income posted as FN-000001.");

  // 2. Hosting paid from the bank: Dr 6100 / Cr 1010 AED 250.
  await record(page, "Expense");
  form = page.getByRole("dialog", { name: "Record expense" });
  await form.getByLabel("Amount (AED)", { exact: true }).fill("250");
  await form.getByRole("combobox", { name: "Category", exact: true }).selectOption({ label: "Hosting and domains · 6100" });
  await form.getByLabel("Supplier", { exact: true }).fill("Cloudway");
  await form.getByLabel("Description", { exact: true }).fill("Annual domain and hosting");
  await form.getByLabel("Reference", { exact: true }).fill("CW-" + stamp);
  await form.getByRole("button", { name: "Post", exact: true }).click();
  await toast(page, "Expense posted as FN-000002.");

  // 3. Transfer AED 1,000 from the bank to petty cash (internal, not income or expense).
  await record(page, "Transfer");
  form = page.getByRole("dialog", { name: "Transfer between accounts" });
  await form.getByLabel("Amount (AED)", { exact: true }).fill("1000");
  await pick(form.getByRole("combobox", { name: "From", exact: true }), "1010 ");
  await pick(form.getByRole("combobox", { name: "To", exact: true }), "1000 ");
  await form.getByLabel("Description", { exact: true }).fill("Petty cash float");
  await form.getByRole("button", { name: "Post", exact: true }).click();
  await toast(page, "Transfer posted as FN-000003.");

  // 4. A cash expense entered in error, then reversed (never edited or deleted).
  await record(page, "Expense");
  form = page.getByRole("dialog", { name: "Record expense" });
  await form.getByLabel("Amount (AED)", { exact: true }).fill("40");
  await form.getByRole("combobox", { name: "Category", exact: true }).selectOption({ label: "Office and administration · 6400" });
  await pick(form.getByRole("combobox", { name: "Paid from", exact: true }), "1000 ");
  await form.getByLabel("Description", { exact: true }).fill("Stationery (duplicate entry)");
  await form.getByRole("button", { name: "Post", exact: true }).click();
  await toast(page, "Expense posted as FN-000004.");
  await page.getByRole("navigation", { name: "Finance views" }).getByRole("link", { name: "Transactions" }).click();
  await page.getByRole("button", { name: "FN-000004", exact: true }).click();
  const detail = page.getByRole("dialog", { name: "FN-000004 · Expense" });
  await expect(detail.getByText("Total · balanced")).toBeVisible();
  await detail.getByRole("button", { name: "Reverse" }).click();
  const rev = page.getByRole("dialog", { name: "Reverse FN-000004" });
  await rev.getByLabel("Reason", { exact: true }).fill("Duplicate of a receipt already recorded");
  await rev.getByRole("button", { name: "Post reversal" }).click();
  await toast(page, "FN-000004 reversed.");
  await expect(detail.getByText("Reversed by")).toBeVisible();
  await pair(page, "transaction-detail", false);
  await detail.getByRole("button", { name: "Close dialog" }).click();
  await expect(page.getByRole("row").filter({ hasText: "FN-000005" }).getByText("Reversal", { exact: true })).toBeVisible();
  await pair(page, "transactions");

  // 5. Approve and record the founder's request: Dr 6100 / Cr 2000 (owed to the founder) AED 120.
  await page.getByRole("navigation", { name: "Finance views" }).getByRole("link", { name: "Expense requests" }).click();
  await page.getByRole("button", { name: "Design tool seat " + stamp }).click();
  const decide = page.getByRole("dialog", { name: "Design tool seat " + stamp });
  await expect(decide.getByRole("button", { name: "Reject" })).toBeDisabled();
  await pair(page, "request-approval", false);
  await decide.getByRole("button", { name: "Approve" }).click();
  await toast(page, "Approved. Record it to post the expense.");
  await decide.getByRole("button", { name: "Record expense" }).click();
  const rec = page.getByRole("dialog", { name: "Record · Design tool seat " + stamp });
  await rec.getByRole("button", { name: "Post expense" }).click();
  await toast(page, "Expense posted from the request.");
  await expect(decide.getByText("Recorded", { exact: true })).toBeVisible();
  await expect(decide.getByRole("button", { name: "FN-000006" })).toBeVisible();
  await decide.getByRole("button", { name: "Close dialog" }).click();

  // 6. Subscription renewing in five days: estimate only, reminders at 30/15/7 days fire once.
  await page.goto("/admin/subscriptions");
  await page.getByRole("button", { name: "Subscription", exact: true }).click();
  const sub = page.getByRole("dialog", { name: "New subscription" });
  const renew = new Date(Date.parse(d + "T00:00:00Z") + 5 * 86400000).toISOString().slice(0, 10);
  await sub.getByLabel("Name", { exact: true }).fill("Workspace suite " + stamp);
  await sub.getByLabel("Vendor", { exact: true }).fill("Suiteco");
  await sub.getByLabel("Estimated cost per cycle (AED)", { exact: true }).fill("99");
  await sub.getByLabel("Next renewal date", { exact: true }).fill(renew);
  await sub.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Subscription added.")).toBeVisible();
  const reminders = page.getByRole("region", { name: "Renewal reminders" });
  await expect(reminders.getByText("Workspace suite " + stamp)).toBeVisible();
  await expect(reminders.getByText(/7-day notice/)).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "Workspace suite " + stamp }).getByText("Due within 7 days")).toBeVisible();
  await page.getByRole("button", { name: /^Notifications/ }).click();
  await expect(page.getByRole("dialog").getByText("Workspace suite " + stamp + " renews")).toBeVisible();
  await page.keyboard.press("Escape");
  await pair(page, "subscriptions");

  // 7. Bank reconciliation of the operating account: three statement lines, closing AED 3,750.
  await page.goto("/admin/accounts?view=banking");
  await page.getByRole("button", { name: "Import statement" }).click();
  const st = page.getByRole("dialog", { name: "Import bank statement" });
  await st.getByLabel("Statement reference", { exact: true }).fill("STMT-" + stamp);
  await st.getByLabel("From", { exact: true }).fill(d);
  await st.getByLabel("To", { exact: true }).fill(d);
  await st.getByLabel("Opening balance (AED)", { exact: true }).fill("0");
  await st.getByLabel("Closing balance (AED)", { exact: true }).fill("3750");
  await st
    .getByLabel("Statement lines", { exact: true })
    .fill(`${d},Retainer received,"5,000.00",BK1\n${d},Cloudway hosting,-250,BK2\n${d},Cash withdrawal,-1000,BK3`);
  await expect(st.getByText("matches closing")).toBeVisible();
  await st.getByRole("button", { name: "Import statement" }).click();
  await toast(page, "Statement imported.");
  for (const [bank, ledger] of [
    ["Retainer received 5000.00", "FN-000001 5000"],
    ["Cloudway hosting -250.00", "FN-000002 -250"],
    ["Cash withdrawal -1000.00", "FN-000003 -1000"],
  ]) {
    await page.getByRole("checkbox", { name: "Statement line " + bank }).check();
    await page.getByRole("checkbox", { name: "Ledger line " + ledger }).check();
    await page.getByRole("button", { name: "Match selected" }).click();
    await expect(page.getByRole("checkbox", { name: "Statement line " + bank })).toBeDisabled();
  }
  await expect(page.getByText("Every ledger line is matched.")).toBeVisible();
  await pair(page, "reconciliation");
  await page.getByRole("button", { name: "Finalize" }).click();
  await toast(page, "Reconciliation finalized.");
  await page.getByRole("link", { name: "← Cash & bank" }).click();
  await expect(page.getByRole("row").filter({ hasText: "STMT-" + stamp }).getByText("Finalized")).toBeVisible();
  await pair(page, "cash-and-bank");

  // 8. Statements reconcile to the journals (worked example in docs/archive/reports/PHASE_4_COMPLETION.md).
  // Income 5,000 − expenses (250 + 40 − 40 + 120) = net profit 4,630.
  await page.clock.setFixedTime(new Date(today() + "T00:01:00+04:00"));
  await page.goto("/admin/accounts?view=reports&report=profit-and-loss");
  const report = page.getByRole("region", { name: "Profit and loss" });
  await expect(report.getByRole("row", { name: /Total income/ })).toContainText("5,000.00");
  await expect(report.getByRole("row", { name: /Net profit/ })).toContainText("4,630.00");
  await pair(page, "report-profit-and-loss");
  await page.getByRole("combobox", { name: "Report", exact: true }).selectOption("balance-sheet");
  const bs = page.getByRole("region", { name: "Balance sheet" });
  // Assets: bank 3,750 + cash 1,000 = 4,750 = liabilities 120 (owed to founder) + earnings 4,630.
  await expect(bs.getByRole("row", { name: /Total assets/ })).toContainText("4,750.00");
  await expect(bs.getByRole("row", { name: /Total liabilities/ }).first()).toContainText("120.00");
  await expect(bs.getByText("Liabilities and equity · balances")).toBeVisible();
  await pair(page, "report-balance-sheet");
  await page.getByRole("combobox", { name: "Report", exact: true }).selectOption("cash-flow");
  const cf = page.getByRole("region", { name: "Cash flow" });
  await expect(cf.getByText("reconciles to ledger")).toBeVisible();
  await expect(cf.getByRole("row", { name: /Closing cash/ })).toContainText("4,750.00");
  await expect(cf.getByText(/AED 1,000.00\) are excluded/)).toBeVisible();
  await pair(page, "report-cash-flow");
  await page.getByRole("combobox", { name: "Report", exact: true }).selectOption("trial-balance");
  await expect(page.getByText("Total · balanced")).toBeVisible();
  await pair(page, "report-trial-balance");
  const csv = await page.request.get(`/api/erp/v1/finance/reports/trial-balance.csv?start=${d.slice(0, 8)}01&end=${d}`);
  expect(csv.status()).toBe(200);
  expect(await csv.text()).toContain("1010");

  // 9. Receivables and payables: the founder is owed AED 120.
  await page.goto("/admin/accounts?view=items");
  const ap = page.getByRole("region", { name: "Payables" });
  await expect(ap.getByText("AED 120.00 outstanding")).toBeVisible();
  await pair(page, "receivables-payables");

  // 10. Chart, categories and periods; overview and dashboard read the same journals.
  await page.goto("/admin/accounts?view=setup");
  await expect(page.getByRole("region", { name: "Chart of accounts" }).getByText("Operating bank").first()).toBeVisible();
  await expect(page.getByText("Open · provisional").first()).toBeVisible();
  await pair(page, "chart-and-periods");
  await page.goto("/admin/accounts");
  await expect(page.getByRole("region", { name: "Financial position" }).getByText("AED 4,750.00")).toBeVisible();
  await expect(page.locator(".chart .recharts-area-curve").first()).toBeVisible();
  await pair(page, "finance-overview");
  await page.goto("/admin/dashboard");
  const perf = page.getByRole("region", { name: "Financial performance" });
  await expect(perf.getByText("Live")).toBeVisible();
  await expect(perf.getByText("AED 5,000")).toBeVisible();
  await expect(page.getByText("Demo data")).toHaveCount(0);
  await expect(perf.locator(".recharts-area-curve").first()).toBeVisible();
  await pair(page, "dashboard-live-finance");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await page.goto("/admin/accounts");
  await expect(page.getByRole("region", { name: "Financial position" })).toBeVisible();
  await expect(page.locator(".chart .recharts-area-curve").first()).toBeVisible();
  await capture(page, "finance-overview-dark-1440", true);
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  expect(errors).toEqual([]);
});

test("read-only founder requests a renewal payment and sees live, unchanged books", async ({ page }) => {
  page.setDefaultTimeout(10000);
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, FOUNDER);
  await page.goto("/admin/subscriptions");
  const row = page.getByRole("row").filter({ hasText: "Workspace suite" }).first();
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Request payment" }).click();
  const dlg = page.getByRole("dialog", { name: /Request payment/ });
  await dlg.getByRole("button", { name: "Send to finance" }).click();
  await expect(page.getByText("Payment request sent to finance.")).toBeVisible();
  await expect(row.getByRole("link", { name: "Request open" })).toBeVisible();
  await capture(page, "subscriptions-founder-390", true);
  await page.clock.setFixedTime(new Date(today() + "T00:01:00+04:00"));
  await page.goto("/admin/accounts?view=reports&report=balance-sheet");
  await expect(page.getByText("Liabilities and equity · balances")).toBeVisible();
  // A payment request posts nothing: assets are unchanged.
  await expect(page.getByRole("row", { name: /Total assets/ })).toContainText("4,750.00");
  await capture(page, "report-balance-sheet-founder-390", true);
});
