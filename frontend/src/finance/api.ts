import type { User } from "../data";
import { CrmError, type Row } from "../crm/model";

/** Calls /api/erp/v1/finance…; POST commands carry an idempotency key. */
export async function fin<T>(
  path: string,
  user: User,
  method = "GET",
  body?: unknown,
  key?: string,
  filename?: string,
): Promise<T> {
  const file = body instanceof File;
  const response = await fetch("/api/erp/v1/finance" + path, {
    method,
    headers: {
      "X-CSRF-Token": user.csrf,
      ...(method === "POST" ? { "Idempotency-Key": key || crypto.randomUUID() } : {}),
      ...(file
        ? { "X-Filename": encodeURIComponent(filename || "") }
        : body === undefined
          ? {}
          : { "Content-Type": "application/json" }),
    },
    body: file ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401) location.replace("/admin/login");
    const d = await response.json().catch(() => ({}));
    const detail = d.detail;
    throw new CrmError(
      response.status === 403 && typeof detail === "string"
        ? detail
        : typeof detail === "string"
          ? detail
          : Array.isArray(detail)
            ? detail
                .map((e: { loc: string[]; msg: string }) => {
                  const field = e.loc.slice(1).filter((x) => typeof x === "string").join(" ");
                  return (field ? field.replace(/_/g, " ") + ": " : "") + e.msg.replace(/^Value error, /, "");
                })
                .join("; ")
            : "The request could not be completed. Please retry.",
    );
  }
  return response.json();
}

/** AED with two decimals and grouping, e.g. 12,500.00. Negative values keep their sign. */
export function aed(value: string | number | null | undefined) {
  const n = Number(value ?? 0);
  return new Intl.NumberFormat("en-AE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n);
}

/** Positive decimal string check matching the server rule (no floats sent). */
export const validAmount = (v: string) => /^\d{1,13}(\.\d{1,2})?$/.test(v.replace(/,/g, "").trim()) && Number(v.replace(/,/g, "")) > 0;
export const cleanAmount = (v: string) => v.replace(/,/g, "").trim();

export type Account = {
  id: number;
  code: string;
  name: string;
  kind: "asset" | "liability" | "equity" | "income" | "expense";
  control: string;
  term: string;
  cash_flow: string;
  active: boolean;
  postable: boolean;
  system: boolean;
  description: string;
  bank_name: string;
  account_mask: string;
  balance: string;
  posted: boolean;
  version: number;
};
export type Category = {
  id: number;
  code: string;
  name: string;
  account_id: number;
  account_code: string;
  account_name: string;
  misc: boolean;
  active: boolean;
  description: string;
  version: number;
};
export type Counterparty = { id: number; kind: string; name: string; client_id: number | null; user_id: number | null };
export type Trend = { month: string; key: string; revenue: string; expenses: string; profit: string };
export type Renewal = Row & {
  name: string;
  vendor: string;
  amount: string;
  cadence: string;
  renewal_date: string;
  days_left: number;
  notices: number[];
  stage: string;
  category: string;
};
export type FinanceOverview = {
  today: string;
  period: string;
  month_start: string;
  revenue: string;
  expenses: string;
  profit: string;
  cash_received: string;
  cash_paid: string;
  cash: string;
  cash_accounts: { id: number; code: string; name: string; control: string; balance: string; bank_name: string; account_mask: string; active: boolean }[];
  receivables: string;
  receivables_overdue: string;
  customer_credits: string;
  payables: string;
  payables_overdue: string;
  customer_advances: string;
  prepaid: string;
  recurring_estimate: string;
  trend: Trend[];
  pending_requests: number;
  approved_unrecorded: number;
  my_requests: number;
  renewals: Renewal[];
  open_period: Row | null;
  last_closed: string | null;
  recent: Row[];
  breakdown: { category: string; amount: string }[];
  has_postings: boolean;
  can_write: boolean;
};
export type FinanceEvent = Row & {
  number: string;
  kind: string;
  effective_date: string;
  description: string;
  reference: string;
  amount: string;
  counterparty: string | null;
  project: string | null;
  cash_account: string | null;
  category: string | null;
  reversed_by: string | null;
  reversed_by_id: number | null;
  reverses: number | null;
  reverses_number?: string;
  prepared_by_name: string;
  posted_at: string;
  request_id: number | null;
  lines?: (Row & { code: string; account: string; control: string; debit: string; credit: string; counterparty: string | null; project: string | null; category: string | null; residual?: string; memo: string })[];
  settlements?: Row[];
  files?: Row[];
  prepaid?: Row & { months: { month: string; amount: string; recognized: boolean; due: boolean }[]; recognized: string; remaining: string };
};
export type OpenItem = Row & {
  number: string;
  kind: string;
  description: string;
  counterparty: string;
  counterparty_id: number;
  effective_date: string;
  due_date: string | null;
  side: "debit" | "credit";
  original: string;
  residual: string;
  bucket?: string;
  days_overdue?: number;
};
export type ExpenseRequest = Row & {
  title: string;
  description: string;
  amount: string;
  expense_date: string;
  status: string;
  category: string;
  category_id: number;
  misc: boolean;
  project: string | null;
  project_id: number | null;
  supplier: string;
  paid_by: "company" | "claimant";
  receipt_note: string;
  claimant: string;
  claimant_id: number;
  decision_note: string;
  decided_by_name?: string;
  self_approved: boolean;
  event_id: number | null;
  event_number: string | null;
  subscription_id: number | null;
  version: number;
  history?: (Row & { action: string; note: string; actor_name: string; at: string })[];
  files?: Row[];
};

export const kindLabel: Record<string, string> = {
  income: "Income",
  expense: "Expense",
  receipt: "Customer receipt",
  payment: "Supplier payment",
  transfer: "Transfer",
  journal: "Journal",
  opening: "Opening balance",
  recognition: "Advance recognized",
  prepaid_recognition: "Prepaid recognized",
  reversal: "Reversal",
};
export const statusLabel: Record<string, string> = {
  draft: "Draft",
  submitted: "Awaiting finance",
  returned: "Returned to you",
  approved: "Approved · to record",
  rejected: "Rejected",
  recorded: "Recorded",
  withdrawn: "Withdrawn",
};
export const statusClass = (s: string) =>
  s === "recorded" || s === "approved" ? "ok" : s === "submitted" ? "warn" : s === "rejected" || s === "returned" ? "bad" : "";
export const financeLink = (view = "", params = "") =>
  "/admin/accounts" + (view ? "?view=" + view : "") + (params ? (view ? "&" : "?") + params : "");
export const eventLink = (id: number) => "/admin/accounts?view=transactions&event=" + id;
export const requestLink = (id: number) => "/admin/accounts?view=requests&request=" + id;
