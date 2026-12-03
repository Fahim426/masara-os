import type { User } from "../data";
import { CrmError, type Row } from "../crm/model";

/** Calls /api/erp/v1/{area}…; POST commands carry an idempotency key. */
export async function call<T>(area: "billing" | "reports" | "documents-hub", path: string, user: User, method = "GET", body?: unknown, key?: string): Promise<T> {
  const response = await fetch(`/api/erp/v1/${area}${path}`, {
    method,
    headers: {
      "X-CSRF-Token": user.csrf,
      ...(method === "POST" ? { "Idempotency-Key": key || crypto.randomUUID() } : {}),
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401) location.replace("/admin/login");
    const d = await response.json().catch(() => ({}));
    const detail = d.detail;
    throw new CrmError(
      typeof detail === "string"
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
export const bill = <T,>(path: string, user: User, method = "GET", body?: unknown, key?: string) => call<T>("billing", path, user, method, body, key);
export const rep = <T,>(path: string, user: User) => call<T>("reports", path, user);

export type DocKind = "quotation" | "invoice" | "receipt" | "credit_note";
export type DocRow = Row & {
  kind: DocKind;
  number: string | null;
  revision: number;
  status: string;
  status_effective: string;
  inv_type: "advance" | "milestone" | "final" | null;
  client_id: number | null;
  client_name: string;
  project_id: number | null;
  parent_id: number | null;
  title: string;
  reference: string;
  issue_date: string | null;
  due_date: string | null;
  subtotal: string;
  discount_total: string;
  total: string;
  prior_billed: string;
  advance_applied: string;
  amount_due: string;
  balance?: string;
  settled?: string;
  credited?: string;
  overdue_days?: number;
  state?: string;
  version: number;
  notes: string;
  terms: string;
  created_by: number;
  created_by_name?: string;
  accepted_by_name?: string | null;
  closed_reason?: string | null;
};
export type DocLine = Row & { title: string; description: string; quantity: string; rate: string; discount_kind: string; discount_value: string; amount: string; discount_label: string };
export type Plan = { quotation_total: string; advance_invoiced: string; milestone_invoiced: string; advance_unapplied: string; remaining: string; final_issued: boolean };
export type DocDetail = DocRow & {
  lines: DocLine[];
  events: (Row & { kind: string; summary: string; actor_name: string | null; created_at: string })[];
  revisions?: { id: number; number: string | null; revision: number; status: string }[];
  invoices?: DocRow[];
  credit_notes?: DocRow[];
  payments?: (Row & { number: string; effective_date: string; method: string; reference: string; applied: string; reversed: boolean })[];
  plan?: Plan;
  parent?: { id: number; number: string; kind: string; total: string };
  unapplied?: string;
  payment?: Row;
};
export type Payment = Row & { number: string; customer: string; effective_date: string; amount: string; method: string; reference: string; reversed: boolean; receipt_id: number | null; client_id: number | null };
export type Profile = Record<string, string | number | string[] | null> & { version: number; warnings: string[] };

export const statusLabel: Record<string, string> = {
  draft: "Draft", issued: "Issued", accepted: "Accepted", rejected: "Declined", superseded: "Superseded", expired: "Expired",
  partial: "Part paid", paid: "Paid", overdue: "Overdue", void: "Void",
};
export const docWord: Record<DocKind, string> = { quotation: "Quotation", invoice: "Invoice", receipt: "Receipt", credit_note: "Credit note" };
export const pdfHref = (id: number, inline = false) => `/api/erp/v1/billing/documents/${id}/pdf${inline ? "?inline=true" : ""}`;
export const previewHref = (id: number) => `/api/erp/v1/billing/documents/${id}/preview.html`;
export const hub = <T,>(path: string, user: User) => call<T>("documents-hub", path, user);
