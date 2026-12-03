import type { User } from "../data";
import { CrmError, type Row } from "../crm/model";

export const projectStatuses = ["Planning", "Active", "On hold", "Completed", "Cancelled"] as const;
export const taskStatuses = ["To do", "In progress", "Blocked", "Review", "Done"] as const;
export const taskPriorities = ["Low", "Normal", "High", "Urgent"] as const;

export type Member = { user_id: number; name: string; role: string };
export type Milestone = {
  id: number;
  name: string;
  due: string | null;
  done: boolean;
  task_total: number;
  task_done: number;
};
export type Project = {
  id: number;
  ref: string;
  name: string;
  client_id: number;
  client_name: string;
  lead_id: number | null;
  lead_ref?: string | null;
  lead_name?: string | null;
  owner_id: number;
  owner: string;
  description: string;
  status: string;
  priority: string;
  start_date: string | null;
  due_date: string | null;
  budget: string | null;
  estimated_hours: string | null;
  archived: boolean;
  version: number;
  progress: number;
  health: string;
  task_total: number;
  task_done: number;
  task_overdue: number;
  member_count: number;
  hours_logged: number;
  members?: Member[];
  milestones?: Milestone[];
  status_counts?: Record<string, number>;
  meetings?: Row[];
  files?: Row[];
  timeline?: Row[];
  time_by_member?: { user_id: number; name: string; hours: number }[];
  profitability?: {
    budget: string | null;
    estimated_hours: string | null;
    logged_hours: number;
    effort_used: number | null;
    /** Posted ledger amounts tagged to this project (Phase 4). */
    revenue: string;
    costs: string;
    margin: string;
    note: string;
  };
};
export type Task = {
  id: number;
  ref: string;
  project_id: number;
  project_name: string;
  milestone_id: number | null;
  milestone_name: string | null;
  parent_id: number | null;
  title: string;
  description: string | null;
  assignee_id: number | null;
  assignee: string;
  status: string;
  priority: string;
  due: string | null;
  estimate_hours: string | null;
  position: number;
  archived: boolean;
  version: number;
  completed_at: string | null;
  subtask_total: number;
  subtask_done: number;
  comment_count: number;
  subtasks?: Task[];
  comments?: Row[];
  timeline?: Row[];
  files?: Row[];
  hours_logged?: number;
  parent_title?: string | null;
};
export type Delivery = {
  today: string;
  week: { start: string; end: string };
  active_projects: number;
  by_status: Record<string, number>;
  projects: Project[];
  at_risk: number;
  planned_budget: string;
  open_tasks: number;
  overdue_tasks: number;
  completed_week: number;
  hours_week: number;
  my_hours_week: number;
  my_open: number;
  my_overdue: number;
  my_due_today: number;
  my_tasks: Task[];
  my_update_today: boolean;
  updates_today: number;
  team_size: number;
  reminders: { kind: "task" | "milestone"; id: number; title: string; project: string; project_id: number; due: string | null }[];
  activity: Row[];
};
export type Weekly = {
  start: string;
  end: string;
  people: {
    user_id: number;
    name: string;
    completed: number;
    completed_titles: string[];
    open: number;
    overdue: number;
    hours: number;
    updates: number;
    expected_updates: number;
    blockers: { day: string; text: string }[];
  }[];
  projects: (Project & { completed_week: number; open: number; hours_week: number })[];
  totals: { completed: number; hours: number; updates: number; blockers: number; overdue: number };
};

/** Calls /api/erp/v1/projects…; creates carry an idempotency key, edits a version. */
export async function call<T>(
  path: string,
  user: User,
  method = "GET",
  body?: unknown,
  key?: string,
  filename?: string,
): Promise<T> {
  const file = body instanceof File;
  const response = await fetch("/api/erp/v1/projects" + path, {
    method,
    headers: {
      "X-CSRF-Token": user.csrf,
      ...(method === "POST" ? { "Idempotency-Key": key || crypto.randomUUID() } : {}),
      ...(file ? { "X-Filename": encodeURIComponent(filename || "") } : body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: file ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401) location.replace("/admin/login");
    const d = await response.json().catch(() => ({}));
    const detail = d.detail;
    throw new CrmError(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((e: { loc: string[]; msg: string }) => e.msg.replace(/^Value error, /, "")).join("; ")
          : "The request could not be completed. Please retry.",
    );
  }
  return response.json();
}

export const projectLink = (id: number, tab = "") =>
  "/admin/projects?project=" + id + (tab ? "&tab=" + tab : "");
export const hours = (n: number) => (n % 1 ? n.toFixed(1) : String(n)) + " h";
export const healthClass = (h: string) =>
  h === "On track" || h === "Completed" ? "ok" : h === "At risk" || h === "On hold" ? "warn" : h === "Overdue" ? "bad" : "";
export function mondayOf(day: string) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return d.toISOString().slice(0, 10);
}
export function shiftDay(day: string, n: number) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
