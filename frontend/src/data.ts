import type { Summary } from "./crm/model";
import type { Delivery } from "./projects/api";
import type { FinanceOverview } from "./finance/api";

export type Status = "live" | "partial" | "planned";
export interface NavChild {
  label: string;
  href: string;
}
export interface NavItem {
  key: string;
  label: string;
  route: string;
  status: Status;
  phase?: string;
  children?: NavChild[];
}
/** Approved V1 modules. Procurement, inventory, HR and payroll are excluded. */
export const nav: NavItem[] = [
  { key: "dashboard", label: "Overview", route: "dashboard", status: "live" },
  {
    key: "crm",
    label: "CRM & Sales",
    route: "crm",
    status: "live",
    children: [
      { label: "CRM overview", href: "/admin/crm" },
      { label: "Pipeline", href: "/admin/crm?view=pipeline" },
      { label: "Leads", href: "/admin/crm?view=leads" },
      { label: "Clients", href: "/admin/crm?view=clients" },
      { label: "Enquiries", href: "/admin/crm?view=enquiries" },
      { label: "Meetings", href: "/admin/crm?view=meetings" },
      { label: "Follow-ups", href: "/admin/crm?view=followups" },
      { label: "Activity", href: "/admin/crm?view=activity" },
    ],
  },
  {
    key: "quotations",
    label: "Quotations",
    route: "quotations",
    status: "planned",
    phase: "Separately approved increment",
  },
  {
    key: "projects",
    label: "Projects",
    route: "projects",
    status: "live",
    children: [
      { label: "All projects", href: "/admin/projects" },
      { label: "All tasks", href: "/admin/projects?view=tasks" },
      { label: "Team activity", href: "/admin/projects?view=activity" },
      { label: "Weekly report", href: "/admin/projects?view=report" },
    ],
  },
  {
    key: "workspace",
    label: "My Workspace",
    route: "workspace",
    status: "live",
  },
  {
    key: "invoices",
    label: "Invoices",
    route: "invoices",
    status: "planned",
    phase: "Phase 5",
  },
  {
    key: "accounts",
    label: "Finance",
    route: "accounts",
    status: "live",
    children: [
      { label: "Finance overview", href: "/admin/accounts" },
      { label: "Transactions", href: "/admin/accounts?view=transactions" },
      { label: "Expense requests", href: "/admin/accounts?view=requests" },
      { label: "Receivables & payables", href: "/admin/accounts?view=items" },
      { label: "Cash & bank", href: "/admin/accounts?view=banking" },
      { label: "Financial reports", href: "/admin/accounts?view=reports" },
      { label: "Chart & periods", href: "/admin/accounts?view=setup" },
    ],
  },
  {
    key: "subscriptions",
    label: "Subscriptions & Renewals",
    route: "subscriptions",
    status: "live",
  },
  {
    key: "documents",
    label: "Documents",
    route: "documents",
    status: "planned",
    phase: "Phase 6",
  },
  {
    key: "reports",
    label: "Reports & Analytics",
    route: "reports",
    status: "partial",
  },
  { key: "settings", label: "Settings", route: "settings", status: "partial" },
];
export const pages = nav.map((n) => n.label);
export function destinations(query: string) {
  const q = query.trim().toLowerCase();
  return nav.filter(
    (p) =>
      p.label.toLowerCase().includes(q) ||
      (p.children || []).some((c) => c.label.toLowerCase().includes(q)),
  );
}
export function currentNav(path = location.pathname) {
  const key = path.replace(/^\/admin\/?/, "").split("/")[0] || "dashboard";
  return nav.find((n) => n.route === key) || nav[0];
}
export function amount(value: string | number) {
  return Intl.NumberFormat("en-AE", { maximumFractionDigits: 2 }).format(
    Number(value),
  );
}
/** Compact AED figure for dense cards: 154,900 → 154.9K. */
export function compact(value: string | number) {
  return Intl.NumberFormat("en-AE", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(Number(value));
}
export interface User {
  id: number;
  name: string;
  email: string;
  csrf: string;
  admin: boolean;
  founder: boolean;
  canReadFinance: boolean;
  canWriteFinance: boolean;
}
export interface Overview {
  crm: Summary;
  period: string;
  demo: boolean;
  revenue: string;
  expenses: string;
  profit: string;
  outstanding: string;
  /** Live Phase 3 delivery figures (null for non-founders). */
  delivery: Delivery | null;
  /** Live Phase 4 finance overview from posted journals (null for non-founders). */
  finance: FinanceOverview | null;
  trend: { month: string; revenue: string; expenses: string }[];
}
export function role(u: User) {
  return u.canWriteFinance
    ? "Finance founder"
    : u.admin
      ? "Founder · Administrator"
      : u.founder
        ? "Founder"
        : "Member";
}
export async function api<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const r = await fetch("/api/erp/v1/" + path, options);
  if (!r.ok) {
    if (r.status === 401 && location.pathname != "/admin/login") {
      location.replace("/admin/login");
    }
    throw new Error(
      r.status === 401
        ? "Email or password is incorrect."
        : r.status === 429
          ? "Too many attempts. Try again in ten minutes."
          : r.status === 403
            ? "You do not have access to this information."
            : "The request could not be completed. Please retry.",
    );
  }
  return r.json();
}
