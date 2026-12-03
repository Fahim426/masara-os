import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  ArrowLeft,
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  CircleCheckBig,
  Clock3,
  Download,
  FolderKanban,
  LayoutGrid,
  List as ListIcon,
  Paperclip,
  Pencil,
  Plus,
  Search,
  TriangleAlert,
  UserMinus,
  Users,
  X,
} from "lucide-react";
import { amount } from "../data";
import { useShell } from "../shell/Shell";
import { Link, navigate, useLocation } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, initials, recordLink, request, text, type Row } from "../crm/model";
import {
  call,
  healthClass,
  hours,
  mondayOf,
  projectLink,
  projectStatuses,
  shiftDay,
  taskStatuses,
  type Delivery,
  type Project,
  type Task,
  type Weekly,
} from "./api";
import { ProjectForm, TaskDetail, TaskForm, Modal } from "./Forms";
import { TaskBoard } from "./TaskBoard";
import "./projects.css";

const views = [
  ["overview", "Projects"],
  ["tasks", "All tasks"],
  ["activity", "Team activity"],
  ["report", "Weekly report"],
] as const;
const tabs = [
  ["overview", "Overview"],
  ["tasks", "Tasks"],
  ["timeline", "Timeline"],
  ["files", "Files & meetings"],
] as const;

const eventLabels: Record<string, string> = {
  "project.created": "Project created",
  "project.updated": "Project updated",
  "project.archived": "Project archived",
  "project.restored": "Project restored",
  "team.set": "Team assembled",
  "member.added": "Team member added",
  "member.removed": "Team member removed",
  "owner.changed": "Project lead changed",
  "status.changed": "Status changed",
  "milestone.added": "Milestone added",
  "milestone.updated": "Milestone updated",
  "milestone.completed": "Milestone completed",
  "milestone.reopened": "Milestone reopened",
  "task.created": "Task created",
  "subtask.created": "Subtask created",
  "task.status": "Task moved",
  "task.completed": "Task completed",
  "task.assigned": "Task assigned",
  "task.updated": "Task updated",
  "task.archived": "Task archived",
  "task.restored": "Task restored",
  "task.commented": "Comment",
  "time.logged": "Time logged",
  "time.removed": "Time entry removed",
  "file.attached": "File attached",
  "meeting.recorded": "Meeting recorded",
};
export const projectEventLabel = (k: string) => eventLabels[k] || k;

export function ProjectTimeline({ items, showProject }: { items: Row[]; showProject?: boolean }) {
  if (!items.length) return <p className="empty-inline">No activity recorded yet.</p>;
  return (
    <ol className="timeline">
      {items.map((r) => {
        const kind = text(r, "kind");
        return (
          <li key={r.id} className={"tl-p-" + kind.split(".")[0]}>
            <i aria-hidden />
            <div>
              <b>{projectEventLabel(kind)}</b>
              <p>
                {showProject && (
                  <>
                    <Link href={projectLink(Number(r.project_id))}>{text(r, "project_name")}</Link>
                    {" · "}
                  </>
                )}
                {text(r, "summary")}
              </p>
              <small>
                {text(r, "actor_name") || "Founder"} · {dubaiDate(text(r, "at"))}
              </small>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function Progress({ value, label }: { value: number; label: string }) {
  return (
    <span className="progress-wrap">
      <span className="progress" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <i style={{ width: value + "%" }} />
      </span>
      <small>{value}%</small>
    </span>
  );
}

function Pager({ page, total, size, set }: { page: number; total: number; size: number; set: (n: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <nav className="pager" aria-label="Pagination">
      <span>
        {total} record{total === 1 ? "" : "s"} · page {page} of {pages}
      </span>
      <button className="icon-btn" aria-label="Previous page" disabled={page <= 1} onClick={() => set(page - 1)}>
        <ChevronLeft size={18} />
      </button>
      <button className="icon-btn" aria-label="Next page" disabled={page >= pages} onClick={() => set(page + 1)}>
        <ChevronRight size={18} />
      </button>
    </nav>
  );
}

export function ProjectsWorkspace() {
  const { user, crm, refreshCrm } = useShell();
  const path = useLocation();
  const params = useMemo(() => new URLSearchParams(path.split("?")[1] || ""), [path]);
  const view = params.get("view") || "overview";
  const projectId = Number(params.get("project")) || 0;
  const tab = params.get("tab") || "overview";
  const founders = crm?.founders || [];
  const [tick, setTick] = useState(0);
  const changed = useCallback(() => {
    setTick((n) => n + 1);
    refreshCrm();
  }, [refreshCrm]);
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const say = useCallback((t: string, error?: boolean) => setMessage({ text: t, error }), []);
  const [dialog, setDialog] = useState<"" | "project" | "task" | "edit">("");
  const [openTask, setOpenTask] = useState<number>();
  const closeTask = useCallback(() => setOpenTask(undefined), []);

  // Deep links: ?create=project|task from the Create menu, ?task=ID from search and reminders.
  useEffect(() => {
    const c = params.get("create");
    const t = Number(params.get("task")) || 0;
    if (c !== "project" && c !== "task" && !t) return;
    if (c === "project" || c === "task") setDialog(c);
    if (t) setOpenTask(t);
    const next = new URLSearchParams(params);
    next.delete("create");
    next.delete("task");
    navigate("/admin/projects" + (next.toString() ? "?" + next : ""), true);
  }, [params]);
  // Messages clear on navigation, except one raised by the action that navigated (e.g. "Project created.").
  const keepMessage = useRef(false);
  useEffect(() => {
    if (keepMessage.current) keepMessage.current = false;
    else setMessage(undefined);
  }, [view, projectId]);

  const heading = (
    <div className="page-head">
      <div>
        <h1>Projects</h1>
        <p>Client delivery, tasks and team progress shared by all four founders.</p>
      </div>
      {!projectId && (
        <div className="head-actions">
          <button className="btn" onClick={() => setDialog("task")}>
            New task
          </button>
          <button className="btn primary" onClick={() => setDialog("project")}>
            <Plus size={16} aria-hidden /> New project
          </button>
        </div>
      )}
    </div>
  );
  return (
    <div className="page projects">
      {heading}
      <nav className="tabs" aria-label="Project views">
        {views.map(([key, label]) => (
          <Link
            key={key}
            href={key === "overview" ? "/admin/projects" : "/admin/projects?view=" + key}
            aria-current={!projectId && view === key ? "page" : undefined}
          >
            {label}
          </Link>
        ))}
      </nav>
      {message && (
        <div className={"toast" + (message.error ? " error" : "")} role={message.error ? "alert" : "status"}>
          {message.text}
          <button className="icon-btn ghost" aria-label="Dismiss message" onClick={() => setMessage(undefined)}>
            <X size={14} />
          </button>
        </div>
      )}
      {projectId ? (
        <ProjectProfile id={projectId} tab={tab} tick={tick} changed={changed} say={say} openTask={setOpenTask} />
      ) : view === "tasks" ? (
        <AllTasks tick={tick} openTask={setOpenTask} />
      ) : view === "activity" ? (
        <Activity />
      ) : view === "report" ? (
        <WeeklyReport />
      ) : (
        <Overview tick={tick} create={() => setDialog("project")} />
      )}
      {dialog === "project" && (
        <ProjectForm
          user={user}
          founders={founders}
          onClose={() => setDialog("")}
          onSaved={(id) => {
            setDialog("");
            changed();
            keepMessage.current = true;
            navigate(projectLink(id));
            say("Project created.");
          }}
        />
      )}
      {dialog === "task" && <QuickTask projectId={projectId} onClose={() => setDialog("")} onSaved={(id) => {
        setDialog("");
        changed();
        setOpenTask(id);
        say("Task created.");
      }} />}
      {openTask && (
        <TaskLoader
          id={openTask}
          onClose={closeTask}
          onChanged={changed}
        />
      )}
    </div>
  );
}

/** New task from the Create menu: choose a project, then its team and milestones apply. */
function QuickTask({ projectId, onClose, onSaved }: { projectId: number; onClose: () => void; onSaved: (id: number) => void }) {
  const { user } = useShell();
  const [list, setList] = useState<Project[]>();
  const [chosen, setChosen] = useState(projectId);
  const [detail, setDetail] = useState<Project>();
  useEffect(() => {
    call<{ items: Project[] }>("?status=open&size=100", user).then((r) => setList(r.items)).catch(() => setList([]));
  }, [user]);
  useEffect(() => {
    if (!chosen) return setDetail(undefined);
    call<Project>("/" + chosen, user).then(setDetail).catch(() => setDetail(undefined));
  }, [chosen, user]);
  if (!list) return null;
  if (!chosen)
    return (
      <Modal title="New task" onClose={onClose}>
        {!list.length ? (
          <Empty title="No open projects" text="Create a project first, then add its tasks." />
        ) : (
          <label className="field wide">
            <span className="field-label">Project</span>
            <select autoFocus value="" onChange={(e) => setChosen(Number(e.target.value))}>
              <option value="">Select a project</option>
              {list.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} · {p.client_name}
                </option>
              ))}
            </select>
          </label>
        )}
      </Modal>
    );
  if (!detail) return null;
  return (
    <TaskForm
      user={user}
      projectId={chosen}
      members={detail.members || []}
      milestones={detail.milestones || []}
      onClose={onClose}
      onSaved={onSaved}
    />
  );
}

export function TaskLoader({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const { user } = useShell();
  const [p, setP] = useState<Project>();
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    call<Task>("/tasks/" + id, user)
      .then((t) => call<Project>("/" + t.project_id, user))
      .then(setP)
      .catch(() => close.current());
  }, [id, user]);
  if (!p) return null;
  return (
    <TaskDetail
      user={user}
      taskId={id}
      members={p.members || []}
      milestones={p.milestones || []}
      onClose={onClose}
      onChanged={onChanged}
    />
  );
}

function Overview({ tick, create }: { tick: number; create: () => void }) {
  const { user, crm } = useShell();
  const [d, setD] = useState<Delivery>();
  const [list, setList] = useState<{ items: Project[]; total: number }>();
  const [error, setError] = useState("");
  const [status, setStatus] = useState("open");
  const [owner, setOwner] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams(
    Object.entries({ status, owner_id: owner, q, page: String(page), size: "20" }).filter(([, v]) => v),
  ).toString();
  useEffect(() => {
    call<Delivery>("/overview", user).then(setD).catch((e) => setError((e as Error).message));
  }, [user, tick]);
  useEffect(() => {
    const t = setTimeout(() => {
      call<{ items: Project[]; total: number }>("?" + query, user)
        .then(setList)
        .catch((e) => setError((e as Error).message));
    }, 120);
    return () => clearTimeout(t);
  }, [user, query, tick]);
  if (error) return <ErrorState message={error} />;
  const metrics: [string, string | number, string, typeof FolderKanban, string][] = d
    ? [
        ["Active projects", d.active_projects, d.at_risk + " at risk or overdue", FolderKanban, "/admin/projects"],
        ["Open tasks", d.open_tasks, d.overdue_tasks + " overdue", ListIcon, "/admin/projects?view=tasks"],
        ["Completed this week", d.completed_week, "Tasks marked done since Monday", CircleCheckBig, "/admin/projects?view=report"],
        ["Hours this week", hours(d.hours_week), "Optional time logged by the team", Clock3, "/admin/projects?view=report"],
      ]
    : [];
  return (
    <>
      {!d ? (
        <div className="metric-grid">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="kpi" />
          ))}
        </div>
      ) : (
        <section className="metric-grid" aria-label="Project metrics">
          {metrics.map(([label, value, note, Icon, href]) => (
            <Link key={label} href={href} className={"kpi" + (label === "Open tasks" && d.overdue_tasks ? " alert" : "")}>
              <span className="kpi-label">
                <Icon size={16} aria-hidden /> {label}
              </span>
              <strong>{value}</strong>
              <span className="kpi-sub">{note}</span>
            </Link>
          ))}
        </section>
      )}
      <div className="toolbar">
        <label className="find">
          <Search size={16} aria-hidden />
          <input
            type="search"
            aria-label="Search projects"
            placeholder="Search project, client or PR-ref"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
          />
        </label>
        <select aria-label="Project status" value={status} onChange={(e) => (setStatus(e.target.value), setPage(1))}>
          <option value="open">Open projects</option>
          <option value="">All statuses</option>
          {projectStatuses.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <select aria-label="Project lead" value={owner} onChange={(e) => (setOwner(e.target.value), setPage(1))}>
          <option value="">All project leads</option>
          {(crm?.founders || []).map((f) => (
            <option key={f.id} value={f.id}>
              {f.name}
            </option>
          ))}
        </select>
        <span className="toolbar-end">
          <a className="btn" href={"/api/erp/v1/projects/projects.csv?" + query} download>
            <Download size={15} aria-hidden /> CSV
          </a>
        </span>
      </div>
      {!list ? (
        <Skeleton className="list" />
      ) : !list.items.length ? (
        <Empty
          title={q || status !== "open" || owner ? "No projects match these filters" : "No projects yet"}
          text="Projects link a CRM client to a team, milestones and tasks."
          action={
            <button className="btn primary" onClick={create}>
              <Plus size={15} aria-hidden /> New project
            </button>
          }
        />
      ) : (
        <div className="card flush">
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Project</th>
                  <th className="hide-sm">Client</th>
                  <th>Progress</th>
                  <th>Health</th>
                  <th className="hide-sm">Lead</th>
                  <th>Deadline</th>
                  <th className="num hide-sm">Planned budget · AED</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((p) => (
                  <tr key={p.id}>
                    <td>
                      <Link href={projectLink(p.id)} className="rowlink">
                        <b>{p.name}</b>
                        <small>
                          {p.ref} · {p.status} · {p.task_done}/{p.task_total} tasks
                        </small>
                      </Link>
                    </td>
                    <td className="hide-sm">
                      <Link href={recordLink("client", p.client_id)}>{p.client_name}</Link>
                    </td>
                    <td>
                      <Progress value={p.progress} label={p.name + " progress"} />
                    </td>
                    <td>
                      <span className={"status " + healthClass(p.health)}>{p.health}</span>
                    </td>
                    <td className="hide-sm">{p.owner}</td>
                    <td className={p.health === "Overdue" ? "late-text" : ""}>{p.due_date ? dubaiDate(p.due_date) : "—"}</td>
                    <td className="num hide-sm">{p.budget === null ? "—" : amount(p.budget)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={page} total={list.total} size={20} set={setPage} />
        </div>
      )}
      <p className="card-note">
        Planned budgets support delivery planning only. They are never counted as revenue or expenses.
      </p>
    </>
  );
}

function AllTasks({ tick, openTask }: { tick: number; openTask: (id: number) => void }) {
  const { user } = useShell();
  const path = useLocation();
  const initial = new URLSearchParams(path.split("?")[1] || "");
  const [mine, setMine] = useState(initial.get("mine") !== "0");
  const [state, setState] = useState(initial.get("state") || "open");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [list, setList] = useState<{ items: Task[]; total: number }>();
  const [error, setError] = useState("");
  const query = new URLSearchParams(
    Object.entries({
      assignee_id: mine ? String(user.id) : "",
      state,
      q,
      page: String(page),
      size: "30",
    }).filter(([, v]) => v),
  ).toString();
  useEffect(() => {
    const t = setTimeout(() => {
      call<{ items: Task[]; total: number }>("/tasks?" + query, user)
        .then(setList)
        .catch((e) => setError((e as Error).message));
    }, 120);
    return () => clearTimeout(t);
  }, [user, query, tick]);
  const today = dubaiToday();
  return (
    <>
      <div className="toolbar">
        <label className="find">
          <Search size={16} aria-hidden />
          <input type="search" aria-label="Search tasks" placeholder="Search task title or TK-ref" value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} />
        </label>
        <span className="seg" role="group" aria-label="Task owner">
          <button aria-pressed={mine} onClick={() => (setMine(true), setPage(1))}>
            Mine
          </button>
          <button aria-pressed={!mine} onClick={() => (setMine(false), setPage(1))}>
            Team
          </button>
        </span>
        <span className="seg" role="group" aria-label="Task state">
          {[
            ["open", "Open"],
            ["overdue", "Overdue"],
            ["today", "Today"],
            ["week", "Next 7 days"],
            ["done", "Done"],
            ["all", "All"],
          ].map(([k, l]) => (
            <button key={k} aria-pressed={state === k} onClick={() => (setState(k), setPage(1))}>
              {l}
            </button>
          ))}
        </span>
        <span className="toolbar-end">
          <a className="btn" href={"/api/erp/v1/projects/tasks.csv?" + query} download>
            <Download size={15} aria-hidden /> CSV
          </a>
        </span>
      </div>
      {error && <ErrorState message={error} />}
      {!list ? (
        <Skeleton className="list" />
      ) : !list.items.length ? (
        <Empty title="No tasks here" text={mine ? "Nothing assigned to you in this view." : "No team tasks in this view."} />
      ) : (
        <div className="card flush">
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Task</th>
                  <th className="hide-sm">Project</th>
                  <th>Status</th>
                  <th className="hide-sm">Assignee</th>
                  <th>Deadline</th>
                </tr>
              </thead>
              <tbody>
                {list.items.map((t) => {
                  const late = !!t.due && t.due < today && t.status !== "Done";
                  return (
                    <tr key={t.id}>
                      <td>
                        <button className="rowlink linkish" onClick={() => openTask(t.id)}>
                          <b>{t.title}</b>
                          <small>
                            {t.ref}
                            {t.parent_id ? " · subtask" : ""} · {t.priority}
                          </small>
                        </button>
                      </td>
                      <td className="hide-sm">
                        <Link href={projectLink(t.project_id, "tasks")}>{t.project_name}</Link>
                      </td>
                      <td>
                        <span className={"status task-" + t.status.toLowerCase().replace(" ", "-")}>{t.status}</span>
                      </td>
                      <td className="hide-sm">{t.assignee || "Unassigned"}</td>
                      <td className={late ? "late-text" : ""}>
                        {late && <TriangleAlert size={13} aria-hidden />}
                        {t.due ? (late ? "Overdue · " : "") + dubaiDate(t.due) : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Pager page={page} total={list.total} size={30} set={setPage} />
        </div>
      )}
    </>
  );
}

function Activity() {
  const { user } = useShell();
  const [page, setPage] = useState(1);
  const [d, setD] = useState<{ items: Row[]; total: number }>();
  useEffect(() => {
    call<{ items: Row[]; total: number }>("/activity?size=30&page=" + page, user).then(setD).catch(() => setD({ items: [], total: 0 }));
  }, [user, page]);
  return (
    <Card title="Team activity" sub="Append-only history across every project" badge={<Badge kind="live">Live</Badge>}>
      {!d ? <Skeleton className="list" /> : <ProjectTimeline items={d.items} showProject />}
      {d && d.total > 30 && <Pager page={page} total={d.total} size={30} set={setPage} />}
    </Card>
  );
}

export function WeeklyReport() {
  const { user } = useShell();
  const [start, setStart] = useState(mondayOf(dubaiToday()));
  const [r, setR] = useState<Weekly>();
  const [error, setError] = useState("");
  useEffect(() => {
    setR(undefined);
    call<Weekly>("/reports/weekly?start=" + start, user).then(setR).catch((e) => setError((e as Error).message));
  }, [user, start]);
  const thisWeek = mondayOf(dubaiToday());
  return (
    <>
      <div className="section-bar">
        <span className="seg week-picker" role="group" aria-label="Report week">
          <button aria-label="Previous week" onClick={() => setStart(shiftDay(start, -7))}>
            <ChevronLeft size={16} />
          </button>
          <span aria-live="polite">
            <CalendarRange size={15} aria-hidden /> {dubaiDate(start)} – {dubaiDate(shiftDay(start, 6))}
          </span>
          <button aria-label="Next week" disabled={start >= thisWeek} onClick={() => setStart(shiftDay(start, 7))}>
            <ChevronRight size={16} />
          </button>
        </span>
        <a className="btn" href={"/api/erp/v1/projects/reports/weekly.csv?start=" + start} download>
          <Download size={15} aria-hidden /> Download CSV
        </a>
      </div>
      {error && <ErrorState message={error} />}
      {!r ? (
        <Skeleton className="list" />
      ) : (
        <>
          <section className="metric-grid" aria-label="Weekly totals">
            {(
              [
                ["Tasks completed", r.totals.completed],
                ["Hours logged", hours(r.totals.hours)],
                ["Daily updates", r.totals.updates],
                ["Open blockers", r.totals.blockers],
              ] as const
            ).map(([label, value]) => (
              <div key={label} className="kpi">
                <span className="kpi-label">{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </section>
          <Card title="Team" sub="Completed work, open load, time and updates per founder" badge={<Badge kind="live">Live</Badge>}>
            <div className="table-scroll">
              <table className="data">
                <thead>
                  <tr>
                    <th>Founder</th>
                    <th className="num">Completed</th>
                    <th className="num">Open</th>
                    <th className="num">Overdue</th>
                    <th className="num">Hours</th>
                    <th className="num">Updates</th>
                  </tr>
                </thead>
                <tbody>
                  {r.people.map((p) => (
                    <tr key={p.user_id}>
                      <td>
                        <span className="with-icon">
                          <span className="mini-avatar" aria-hidden>
                            {initials(p.name)}
                          </span>
                          <b>{p.name}</b>
                        </span>
                      </td>
                      <td className="num">{p.completed}</td>
                      <td className="num">{p.open}</td>
                      <td className={"num" + (p.overdue ? " late-text" : "")}>{p.overdue}</td>
                      <td className="num">{p.hours}</td>
                      <td className="num">
                        {p.updates}/{p.expected_updates}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <div className="dash-row">
            <Card title="Blockers raised" sub="From daily updates this week">
              {!r.people.some((p) => p.blockers.length) ? (
                <p className="empty-inline">No blockers reported.</p>
              ) : (
                <ul className="blocker-list">
                  {r.people.flatMap((p) =>
                    p.blockers.map((b) => (
                      <li key={p.user_id + b.day}>
                        <TriangleAlert size={14} aria-hidden />
                        <span>
                          <b>{p.name}</b> · {dubaiDate(b.day)}
                          <p>{b.text}</p>
                        </span>
                      </li>
                    )),
                  )}
                </ul>
              )}
            </Card>
            <Card title="Completed work" sub="Tasks marked done this week">
              {!r.people.some((p) => p.completed_titles.length) ? (
                <p className="empty-inline">No tasks completed yet this week.</p>
              ) : (
                <ul className="plan-list">
                  {r.people.flatMap((p) =>
                    p.completed_titles.map((t, i) => (
                      <li key={p.user_id + "-" + i}>
                        {t} <small className="muted">· {p.name}</small>
                      </li>
                    )),
                  )}
                </ul>
              )}
            </Card>
          </div>
          <Card title="Projects" sub="Progress and delivery this week">
            {!r.projects.length ? (
              <p className="empty-inline">No active projects.</p>
            ) : (
              <div className="table-scroll">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Project</th>
                      <th>Progress</th>
                      <th className="num">Done this week</th>
                      <th className="num">Open</th>
                      <th className="num hide-sm">Hours</th>
                      <th>Health</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.projects.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <Link href={projectLink(p.id)}>{p.name}</Link>
                        </td>
                        <td>
                          <Progress value={p.progress} label={p.name + " progress"} />
                        </td>
                        <td className="num">{p.completed_week}</td>
                        <td className="num">{p.open}</td>
                        <td className="num hide-sm">{p.hours_week}</td>
                        <td>
                          <span className={"status " + healthClass(p.health)}>{p.health}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </>
  );
}

function ProjectProfile({
  id,
  tab,
  tick,
  changed,
  say,
  openTask,
}: {
  id: number;
  tab: string;
  tick: number;
  changed: () => void;
  say: (t: string, error?: boolean) => void;
  openTask: (id: number) => void;
}) {
  const { user, crm } = useShell();
  const [p, setP] = useState<Project>();
  const [tasks, setTasks] = useState<Task[]>();
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState<"" | "edit" | "task" | "meeting">("");
  const [layout, setLayout] = useState<"board" | "list">(() => (localStorage.getItem("masara-task-layout") === "list" ? "list" : "board"));
  const [kind, setKind] = useState("all");
  const [milestone, setMilestone] = useState("");
  const [member, setMember] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    call<Project>("/" + id, user)
      .then(setP)
      .catch((e) => setError((e as Error).message));
    call<{ items: Task[] }>("/tasks?top=true&size=300&project_id=" + id, user)
      .then((r) => setTasks(r.items))
      .catch(() => setTasks([]));
  }, [id, user, tick]);
  async function act(fn: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await fn();
      say(done);
      changed();
    } catch (e) {
      say((e as Error).message, true);
      changed();
    } finally {
      setBusy(false);
    }
  }
  if (error) return <ErrorState message={error} />;
  if (!p || p.id !== id) return <Skeleton className="page-skeleton" />;
  const founders = crm?.founders || [];
  const outsiders = founders.filter((f) => !p.members?.some((m) => m.user_id === f.id));
  const tabLink = (k: string) => projectLink(id, k === "overview" ? "" : k);
  const timelineKinds: [string, string][] = [
    ["all", "All"],
    ["task", "Tasks"],
    ["milestone", "Milestones"],
    ["status", "Status"],
    ["member", "Team"],
    ["time", "Time"],
    ["meeting", "Meetings"],
    ["file", "Files"],
  ];
  const timeline = (p.timeline || []).filter((e) => {
    const k = text(e, "kind");
    if (kind === "all") return true;
    if (kind === "task") return k.startsWith("task") || k.startsWith("subtask");
    if (kind === "status") return k.startsWith("status") || k.startsWith("project") || k.startsWith("owner");
    if (kind === "member") return k.startsWith("member") || k.startsWith("team");
    return k.startsWith(kind);
  });
  const effort = p.profitability?.effort_used;
  return (
    <div className="profile">
      <header className="profile-head card">
        <Link href="/admin/projects" className="textlink back">
          <ArrowLeft size={15} aria-hidden /> Back to projects
        </Link>
        <div className="profile-title">
          <span className="avatar big" aria-hidden>
            <FolderKanban size={22} />
          </span>
          <div>
            <small className="muted">
              {p.ref} · Client{" "}
              <Link href={recordLink("client", p.client_id)}>{p.client_name}</Link>
              {p.lead_ref && (
                <>
                  {" · Opportunity "}
                  <Link href={recordLink("lead", Number(p.lead_id))}>{p.lead_ref}</Link>
                </>
              )}
            </small>
            <h2 className="profile-name">{p.name}</h2>
            <div className="profile-meta">
              <span className="status plain">{p.status}</span>
              <span className={"status " + healthClass(p.health)}>{p.health}</span>
              <span>Lead: {p.owner}</span>
              {p.due_date && <span>Deadline {dubaiDate(p.due_date)}</span>}
              {p.archived && <Badge kind="warn">Archived</Badge>}
            </div>
          </div>
        </div>
        <div className="project-progress">
          <Progress value={p.progress} label="Project progress" />
          <small>
            {p.task_done} of {p.task_total} tasks done
            {p.task_overdue ? " · " + p.task_overdue + " overdue" : ""}
          </small>
        </div>
        {!p.archived && (
          <div className="profile-actions">
            <button className="btn primary" onClick={() => setDialog("edit")}>
              <Pencil size={14} aria-hidden /> Edit project
            </button>
            <button className="btn" onClick={() => setDialog("task")}>
              <Plus size={14} aria-hidden /> New task
            </button>
            <button className="btn" onClick={() => setDialog("meeting")}>
              Record meeting
            </button>
            <label className="btn file-btn">
              <Paperclip size={14} aria-hidden /> Attach file
              <input
                type="file"
                className="sr-only"
                accept=".txt,.pdf,.png,.jpg,.jpeg"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) void act(() => call("/files?project_id=" + id, user, "POST", file, undefined, file.name), file.name + " attached.");
                }}
              />
            </label>
            {p.status !== "Completed" && (
              <button
                className="btn"
                disabled={busy}
                onClick={() => void act(() => call("/" + id, user, "PATCH", { version: p.version, status: "Completed" }), "Project marked completed.")}
              >
                <CircleCheckBig size={14} aria-hidden /> Mark completed
              </button>
            )}
          </div>
        )}
      </header>
      <nav className="tabs" aria-label="Project sections">
        {tabs.map(([k, label]) => (
          <Link key={k} href={tabLink(k)} aria-current={tab === k ? "page" : undefined}>
            {label}
            {k === "tasks" ? " · " + p.task_total : ""}
          </Link>
        ))}
      </nav>
      {tab === "tasks" ? (
        <>
          <div className="toolbar">
            <select aria-label="Filter by milestone" value={milestone} onChange={(e) => setMilestone(e.target.value)}>
              <option value="">All milestones</option>
              {p.milestones?.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
            <span className="toolbar-end">
              <span className="seg" role="group" aria-label="Task layout">
                {(["board", "list"] as const).map((k) => (
                  <button
                    key={k}
                    aria-pressed={layout === k}
                    onClick={() => {
                      setLayout(k);
                      localStorage.setItem("masara-task-layout", k);
                    }}
                  >
                    {k === "board" ? <LayoutGrid size={15} aria-hidden /> : <ListIcon size={15} aria-hidden />} {k === "board" ? "Board" : "List"}
                  </button>
                ))}
              </span>
              <a className="btn" href={"/api/erp/v1/projects/tasks.csv?project_id=" + id} download>
                <Download size={15} aria-hidden /> CSV
              </a>
              {!p.archived && (
                <button className="btn primary" onClick={() => setDialog("task")}>
                  <Plus size={15} aria-hidden /> New task
                </button>
              )}
            </span>
          </div>
          <p className="board-help muted">
            Drag a card to another column, or use its <b>Move</b> button. Open a task to edit it, add subtasks, comment or attach files.
          </p>
          {!tasks ? (
            <Skeleton className="list" />
          ) : layout === "board" ? (
            <TaskBoard
              items={tasks.filter((t) => !milestone || String(t.milestone_id) === milestone)}
              user={user}
              onOpen={(t) => openTask(t.id)}
              onChanged={changed}
              onMessage={say}
              readOnly={p.archived}
            />
          ) : (
            <div className="card flush">
              <div className="table-scroll">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Task</th>
                      <th>Status</th>
                      <th className="hide-sm">Assignee</th>
                      <th>Deadline</th>
                      <th className="hide-sm">Subtasks</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tasks
                      .filter((t) => !milestone || String(t.milestone_id) === milestone)
                      .map((t) => (
                        <tr key={t.id}>
                          <td>
                            <button className="rowlink linkish" onClick={() => openTask(t.id)}>
                              <b>{t.title}</b>
                              <small>
                                {t.ref}
                                {t.milestone_name ? " · " + t.milestone_name : ""}
                              </small>
                            </button>
                          </td>
                          <td>
                            <select
                              aria-label={"Status of " + t.title}
                              value={t.status}
                              disabled={busy || p.archived}
                              onChange={(e) =>
                                void act(() => call("/tasks/" + t.id, user, "PATCH", { version: t.version, status: e.target.value }), t.title + " moved to " + e.target.value + ".")
                              }
                            >
                              {taskStatuses.map((s) => (
                                <option key={s}>{s}</option>
                              ))}
                            </select>
                          </td>
                          <td className="hide-sm">{t.assignee || "Unassigned"}</td>
                          <td>{t.due ? dubaiDate(t.due) : "—"}</td>
                          <td className="hide-sm">{t.subtask_total ? t.subtask_done + "/" + t.subtask_total : "—"}</td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      ) : tab === "timeline" ? (
        <Card title="Project timeline" sub="Append-only history of this project">
          <div className="seg wrap" role="group" aria-label="Filter project timeline">
            {timelineKinds.map(([k, l]) => (
              <button key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>
                {l}
              </button>
            ))}
          </div>
          <ProjectTimeline items={timeline} />
        </Card>
      ) : tab === "files" ? (
        <div className="dash-row">
          <Card title="Files" sub="TXT, PDF, PNG or JPEG up to 1 MiB, scanned before storage">
            {!p.files?.length ? (
              <p className="empty-inline">No files yet. Use Attach file above.</p>
            ) : (
              <ul className="file-list">
                {p.files.map((f) => (
                  <li key={f.id}>
                    <a href={"/api/erp/v1/projects/files/" + f.id}>
                      <Paperclip size={14} aria-hidden /> {text(f, "name")}
                    </a>
                    <small>
                      {text(f, "uploader")} · {dubaiDate(text(f, "at"))}
                      {f.task_id ? " · task file" : ""}
                    </small>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="Internal meetings" sub="Recorded in CRM meetings and linked to this project">
            {!p.meetings?.length ? (
              <p className="empty-inline">No meetings recorded for this project.</p>
            ) : (
              <ul className="meeting-list">
                {p.meetings.map((m) => (
                  <li key={m.id}>
                    <b>{text(m, "summary")}</b>
                    <small>
                      {dubaiDate(text(m, "at"))} · {text(m, "participants") || text(m, "owner")}
                    </small>
                    {text(m, "decisions") && <p>Decisions: {text(m, "decisions")}</p>}
                    {text(m, "actions") && <p>Actions: {text(m, "actions")}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      ) : (
        <div className="profile-grid">
          <div className="profile-col">
            <Card title="Milestones" sub={(p.milestones || []).filter((m) => m.done).length + " of " + (p.milestones || []).length + " complete"}>
              {!p.milestones?.length && <p className="empty-inline">No milestones yet.</p>}
              <ul className="checklist milestones">
                {p.milestones?.map((m) => (
                  <li key={m.id}>
                    <label>
                      <input
                        type="checkbox"
                        checked={m.done}
                        disabled={busy || p.archived}
                        onChange={(e) =>
                          void act(() => call("/milestones/" + m.id, user, "PATCH", { done: e.target.checked }), m.name + (e.target.checked ? " completed." : " reopened."))
                        }
                      />
                      <span className={m.done ? "done" : ""}>{m.name}</span>
                    </label>
                    <small>
                      {m.task_done}/{m.task_total} tasks{m.due ? " · due " + dubaiDate(m.due) : ""}
                    </small>
                  </li>
                ))}
              </ul>
              {!p.archived && <AddMilestone projectId={id} busy={busy} act={act} />}
            </Card>
            <Card title="Scope">
              {p.description ? <p className="prose-text">{p.description}</p> : <p className="empty-inline">No scope notes yet.</p>}
              <dl className="facts">
                <div>
                  <dt>Start</dt>
                  <dd>{p.start_date ? dubaiDate(p.start_date) : "—"}</dd>
                </div>
                <div>
                  <dt>Deadline</dt>
                  <dd>{p.due_date ? dubaiDate(p.due_date) : "—"}</dd>
                </div>
                <div>
                  <dt>Priority</dt>
                  <dd>{p.priority}</dd>
                </div>
                <div>
                  <dt>Tasks by status</dt>
                  <dd>
                    {taskStatuses
                      .filter((s) => p.status_counts?.[s])
                      .map((s) => s + " " + p.status_counts?.[s])
                      .join(" · ") || "No tasks"}
                  </dd>
                </div>
              </dl>
            </Card>
          </div>
          <div className="profile-col">
            <Card title="Team" sub={p.members?.length + " members"}>
              <ul className="team-list">
                {p.members?.map((m) => (
                  <li key={m.user_id}>
                    <span className="mini-avatar" aria-hidden>
                      {initials(m.name)}
                    </span>
                    <span>
                      <b>{m.name}</b>
                      <small>{m.role || "Member"}</small>
                    </span>
                    {!p.archived && m.user_id !== p.owner_id && (
                      <button
                        className="icon-btn ghost"
                        aria-label={"Remove " + m.name + " from team"}
                        disabled={busy}
                        onClick={() => void act(() => call("/" + id + "/members/" + m.user_id, user, "DELETE"), m.name + " removed from the team.")}
                      >
                        <UserMinus size={15} />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
              {!p.archived && outsiders.length > 0 && (
                <label className="inline-add">
                  <Users size={15} aria-hidden />
                  <select
                    aria-label="Add team member"
                    value={member}
                    disabled={busy}
                    onChange={(e) => {
                      const uid = Number(e.target.value);
                      setMember("");
                      if (uid) void act(() => call("/" + id + "/members", user, "POST", { user_id: uid }), "Team member added.");
                    }}
                  >
                    <option value="">Add a founder to the team</option>
                    {outsiders.map((f) => (
                      <option key={f.id} value={f.id}>
                        {f.name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </Card>
            <Card
              title="Profitability"
              badge={<Badge kind="live">Live</Badge>}
              action={
                <Link href={"/admin/accounts?view=reports&report=project-profitability"} className="textlink">
                  Report
                </Link>
              }
            >
              <dl className="facts">
                <div>
                  <dt>Posted revenue</dt>
                  <dd>AED {amount(p.profitability?.revenue ?? "0")}</dd>
                </div>
                <div>
                  <dt>Posted costs</dt>
                  <dd>AED {amount(p.profitability?.costs ?? "0")}</dd>
                </div>
                <div>
                  <dt>Margin</dt>
                  <dd>AED {amount(p.profitability?.margin ?? "0")}</dd>
                </div>
                <div>
                  <dt>Planned budget</dt>
                  <dd>{p.budget === null ? "Not set" : "AED " + amount(p.budget)}</dd>
                </div>
                <div>
                  <dt>Effort</dt>
                  <dd>
                    {hours(p.hours_logged)} logged
                    {p.estimated_hours ? " of " + Number(p.estimated_hours) + " h estimated" : ""}
                  </dd>
                </div>
              </dl>
              {effort !== null && effort !== undefined && (
                <Progress value={Math.min(effort, 100)} label="Estimated effort used" />
              )}
              {p.time_by_member?.length ? (
                <ul className="mini-bars">
                  {p.time_by_member.map((t) => (
                    <li key={t.user_id}>
                      {t.name} <b>{hours(t.hours)}</b>
                    </li>
                  ))}
                </ul>
              ) : null}
              <p className="card-note">{p.profitability?.note}</p>
            </Card>
            <Card title="Recent activity" action={<Link href={tabLink("timeline")} className="textlink">Timeline</Link>}>
              <ProjectTimeline items={(p.timeline || []).slice(0, 5)} />
            </Card>
          </div>
        </div>
      )}
      {dialog === "edit" && (
        <ProjectForm
          user={user}
          founders={founders}
          project={p}
          onClose={() => setDialog("")}
          onSaved={() => {
            setDialog("");
            say("Project saved.");
            changed();
          }}
        />
      )}
      {dialog === "task" && (
        <TaskForm
          user={user}
          projectId={id}
          members={p.members || []}
          milestones={p.milestones || []}
          onClose={() => setDialog("")}
          onSaved={(tid) => {
            setDialog("");
            say("Task created.");
            changed();
            openTask(tid);
          }}
        />
      )}
      {dialog === "meeting" && (
        <MeetingForm
          projectId={id}
          onClose={() => setDialog("")}
          onSaved={() => {
            setDialog("");
            say("Meeting recorded.");
            changed();
          }}
        />
      )}
    </div>
  );
}

function AddMilestone({ projectId, busy, act }: { projectId: number; busy: boolean; act: (fn: () => Promise<unknown>, done: string) => Promise<void> }) {
  const { user } = useShell();
  const [name, setName] = useState("");
  const [due, setDue] = useState("");
  return (
    <form
      className="inline-add"
      onSubmit={(e) => {
        e.preventDefault();
        if (!name.trim()) return;
        void act(
          () => call("/" + projectId + "/milestones", user, "POST", { name: name.trim(), due: due || null }).then(() => (setName(""), setDue(""))),
          "Milestone added.",
        );
      }}
    >
      <input aria-label="New milestone" placeholder="Add a milestone" maxLength={180} value={name} onChange={(e) => setName(e.target.value)} />
      <input type="date" aria-label="Milestone due date" value={due} onChange={(e) => setDue(e.target.value)} />
      <button className="btn small" disabled={busy || !name.trim()}>
        <Plus size={14} aria-hidden /> Add
      </button>
    </form>
  );
}

/** Internal meeting stored as a CRM meeting linked to the project. */
function MeetingForm({ projectId, onClose, onSaved }: { projectId: number; onClose: () => void; onSaved: () => void }) {
  const { user } = useShell();
  const [v, setV] = useState({ at: "", participants: "", summary: "", decisions: "", actions: "", deadline: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (k: keyof typeof v, value: string) => setV((x) => ({ ...x, [k]: value }));
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await request("meetings", user, "POST", {
        project_id: projectId,
        at: v.at + ":00+04:00",
        participants: v.participants,
        summary: v.summary,
        decisions: v.decisions,
        actions: v.actions,
        deadline: v.deadline || null,
      });
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Record internal meeting" onClose={onClose} busy={busy}>
      <form onSubmit={save}>
        <div className="form-grid">
          <label className="field">
            <span className="field-label">Meeting time (Dubai) *</span>
            <input type="datetime-local" required value={v.at} onChange={(e) => set("at", e.target.value)} />
          </label>
          <label className="field">
            <span className="field-label">Participants</span>
            <input maxLength={500} value={v.participants} onChange={(e) => set("participants", e.target.value)} />
          </label>
          <label className="field wide">
            <span className="field-label">Discussion summary *</span>
            <textarea required rows={2} maxLength={2000} value={v.summary} onChange={(e) => set("summary", e.target.value)} />
          </label>
          <label className="field wide">
            <span className="field-label">Decisions</span>
            <textarea rows={2} maxLength={2000} value={v.decisions} onChange={(e) => set("decisions", e.target.value)} />
          </label>
          <label className="field">
            <span className="field-label">Action items</span>
            <input maxLength={2000} value={v.actions} onChange={(e) => set("actions", e.target.value)} />
          </label>
          <label className="field">
            <span className="field-label">Action deadline</span>
            <input type="date" value={v.deadline} onChange={(e) => set("deadline", e.target.value)} />
          </label>
        </div>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="btn primary" disabled={busy}>
            {busy ? "Saving…" : "Save meeting"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
