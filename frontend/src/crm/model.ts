import type { User } from "../data";
export type Row = { id: number; [key: string]: unknown };
export type List = { items: Row[]; total: number };
export type Founder = { id: number; name: string };
export type Summary = {
  period: {
    days: number;
    label: string;
    start: string;
    end: string;
    timezone: string;
  };
  total: number;
  new: number;
  new_stage: number;
  active: number;
  won: number;
  lost: number;
  won_period: number;
  lost_period: number;
  won_value_period: string;
  conversion: number | null;
  cohort: number;
  cohort_won: number;
  win_rate: number | null;
  my_active: number;
  my_upcoming: number;
  my_overdue: number;
  my_tasks: { total: number; done: number };
  my_leads: Row[];
  upcoming: number;
  overdue: number;
  pipeline_value: string;
  missing_estimates: number;
  pipeline: { stage: string; count: number; value: string; missing: number }[];
  sources: { name: string; count: number }[];
  lost_reasons: { name: string; count: number }[];
  owners: (Founder & { count: number; value: string; won: number })[];
  founders: Founder[];
  activity: Row[];
  reminders: Row[];
  due_company: Row[];
};
export const stages = [
  "New",
  "Contacted",
  "Qualified",
  "Discussion",
  "Proposal",
  "Negotiation",
  "Won",
  "Lost",
];
export const priorities = ["Low", "Normal", "High"];
export const text = (r: Row | undefined, k: string) => String(r?.[k] ?? "");
export const children = (r: Row, k: string) =>
  (Array.isArray(r[k]) ? r[k] : []) as Row[];
export function dubaiDate(value: string) {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Dubai",
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(value.includes("T") ? { hour: "2-digit", minute: "2-digit" } : {}),
  }).format(new Date(value));
}
export const dubaiToday = () =>
  new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Dubai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
export class CrmError extends Error {
  matches: Row[];
  constructor(message: string, matches: Row[] = []) {
    super(message);
    this.matches = matches;
  }
}
export async function request<T>(
  path: string,
  user: User,
  method = "GET",
  body?: unknown,
  key?: string,
  revision?: string,
): Promise<T> {
  const file = body instanceof File;
  const response = await fetch("/api/erp/v1/crm/" + path, {
    method,
    headers: {
      "X-CSRF-Token": user.csrf,
      ...(revision ? { "If-Match": revision } : {}),
      ...(method === "POST"
        ? { "Idempotency-Key": key || crypto.randomUUID() }
        : {}),
      ...(file
        ? {
            "X-Filename": encodeURIComponent(body.name),
            "Content-Type": "text/plain",
          }
        : { "Content-Type": "application/json" }),
    },
    body: file ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401) location.replace("/admin/login");
    const d = (await response.json()).detail;
    throw new CrmError(
      typeof d === "string"
        ? d
        : Array.isArray(d)
          ? d.map((e) => e.loc.slice(1).join(".") + " · " + e.msg).join("; ")
          : d?.message || "Request failed",
      d?.matches || [],
    );
  }
  return response.json();
}
export function recordLink(kind: string, id: number) {
  return "/admin/crm?" + kind + "=" + id;
}
export const openStages = stages.slice(0, -2);
/** Human label for an append-only CRM event kind. */
export function eventLabel(kind: string) {
  const labels: Record<string, string> = {
    "lead.created": "Lead created",
    "lead.updated": "Lead updated",
    "lead.archived": "Lead archived",
    "lead.converted": "Converted to client",
    "stage.changed": "Stage changed",
    "owner.changed": "Ownership changed",
    "duplicate.override": "Duplicate override",
    "client.created": "Client created",
    "client.updated": "Client updated",
    "client.linked": "Client linked",
    "contact.added": "Contact added",
    "enquiry.created": "Enquiry received",
    "enquiry.updated": "Enquiry updated",
    "meeting.recorded": "Meeting recorded",
    "meeting.updated": "Meeting notes updated",
    "followup.created": "Follow-up scheduled",
    "followup.changed": "Follow-up rescheduled",
    "followup.completed": "Follow-up completed",
    "followup.reopened": "Follow-up reopened",
    "communication.logged": "Communication note",
    "file.attached": "Document attached",
  };
  return labels[kind] || kind.replaceAll(".", " ");
}
export function relative(value: string, now = Date.now()) {
  const diff = Math.round((now - new Date(value).getTime()) / 60000);
  if (diff < 1) return "just now";
  if (diff < 60) return diff + " min ago";
  if (diff < 1440) return Math.round(diff / 60) + " h ago";
  if (diff < 10080) return Math.round(diff / 1440) + " d ago";
  return dubaiDate(value);
}
export function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase())
    .join("");
}
