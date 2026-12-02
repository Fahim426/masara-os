import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Paperclip, Plus, Send, X } from "lucide-react";
import type { User } from "../data";
import { dubaiDate, dubaiToday, request, text, type Founder, type Row } from "../crm/model";
import {
  call,
  projectStatuses,
  taskPriorities,
  taskStatuses,
  type Milestone,
  type Project,
  type Task,
} from "./api";

export function Modal({
  title,
  onClose,
  busy,
  wide,
  children,
}: {
  title: string;
  onClose: () => void;
  busy?: boolean;
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <Dialog.Root open onOpenChange={(v) => !v && !busy && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className={"dialog crm-editor" + (wide ? " wide-dialog" : "")}
          aria-describedby={undefined}
          onEscapeKeyDown={(e) => busy && e.preventDefault()}
        >
          <div className="dialog-head">
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close className="icon-btn" aria-label="Close dialog">
              <X size={18} />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function Field({ label, required, hint, wide, children }: { label: string; required?: boolean; hint?: string; wide?: boolean; children: ReactNode }) {
  return (
    // The hint sits outside the label so it does not become part of the control's accessible name.
    <div className={"field" + (wide ? " wide" : "")}>
      <label className="field-contents">
        <span className={"field-label" + (required ? " required" : "")}>{label}</span>
        {children}
      </label>
      {hint && <small className="field-hint">{hint}</small>}
    </div>
  );
}

const blank = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const orNull = (v: string) => (v.trim() === "" ? null : v);

/** Create or edit a project. Only name and client are required. */
export function ProjectForm({
  user,
  founders,
  project,
  onClose,
  onSaved,
}: {
  user: User;
  founders: Founder[];
  project?: Project;
  onClose: () => void;
  onSaved: (id: number) => void;
}) {
  const [v, setV] = useState<Record<string, string>>(() => ({
    name: blank(project?.name),
    client_id: blank(project?.client_id),
    lead_id: blank(project?.lead_id),
    owner_id: blank(project?.owner_id ?? user.id),
    status: project?.status || "Planning",
    priority: project?.priority || "Normal",
    start_date: blank(project?.start_date),
    due_date: blank(project?.due_date),
    budget: blank(project?.budget),
    estimated_hours: blank(project?.estimated_hours),
    description: blank(project?.description),
  }));
  const [team, setTeam] = useState<number[]>([]);
  const [clients, setClients] = useState<Row[]>([]);
  const [clientQuery, setClientQuery] = useState("");
  const [opportunities, setOpportunities] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  useEffect(() => {
    const t = setTimeout(() => {
      request<{ items: Row[] }>("clients?size=50" + (clientQuery ? "&q=" + encodeURIComponent(clientQuery) : ""), user)
        .then((r) => setClients(r.items))
        .catch(() => setClients([]));
    }, 150);
    return () => clearTimeout(t);
  }, [clientQuery, user]);
  useEffect(() => {
    if (!v.client_id) return setOpportunities([]);
    request<Row>("clients/" + v.client_id, user)
      .then((c) => setOpportunities((Array.isArray(c.leads) ? c.leads : []) as Row[]))
      .catch(() => setOpportunities([]));
  }, [v.client_id, user]);
  const selectedClient = project && !clients.some((c) => c.id === project.client_id)
    ? [{ id: project.client_id, name: project.client_name } as Row]
    : [];

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const body = {
      name: v.name,
      client_id: Number(v.client_id),
      lead_id: v.lead_id ? Number(v.lead_id) : null,
      owner_id: Number(v.owner_id),
      status: v.status,
      priority: v.priority,
      start_date: orNull(v.start_date),
      due_date: orNull(v.due_date),
      budget: orNull(v.budget),
      estimated_hours: orNull(v.estimated_hours),
      description: v.description,
    };
    try {
      const r = project
        ? await call<{ id: number }>("/" + project.id, user, "PATCH", { ...body, version: project.version })
        : await call<{ id: number }>("", user, "POST", { ...body, member_ids: team }, key.current);
      onSaved(r.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={project ? "Edit project" : "New project"} onClose={onClose} busy={busy}>
      {!project && <p className="form-intro">Link the project to a CRM client. Name and client are required.</p>}
      <form onSubmit={save}>
        <div className="form-grid">
          <Field label="Project name" required wide>
            <input required maxLength={180} value={v.name} onChange={(e) => set("name", e.target.value)} />
          </Field>
          <Field label="Client" required>
            <input aria-label="Find client" placeholder="Search clients" value={clientQuery} onChange={(e) => setClientQuery(e.target.value)} />
            <select required aria-label="Client" value={v.client_id} onChange={(e) => setV((x) => ({ ...x, client_id: e.target.value, lead_id: "" }))}>
              <option value="">Select a client</option>
              {[...selectedClient, ...clients].map((c) => (
                <option key={c.id} value={c.id}>
                  {text(c, "name")}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Opportunity" hint="Optional. Won or open leads of this client.">
            <select value={v.lead_id} onChange={(e) => set("lead_id", e.target.value)} disabled={!v.client_id}>
              <option value="">No linked opportunity</option>
              {opportunities.map((l) => (
                <option key={l.id} value={l.id}>
                  {"LD-" + String(l.id).padStart(6, "0") + " · " + text(l, "name") + " · " + text(l, "stage")}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Project lead">
            <select value={v.owner_id} onChange={(e) => set("owner_id", e.target.value)}>
              {founders.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Project status">
            <select value={v.status} onChange={(e) => set("status", e.target.value)}>
              {projectStatuses.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          <Field label="Start date">
            <input type="date" value={v.start_date} onChange={(e) => set("start_date", e.target.value)} />
          </Field>
          <Field label="Deadline">
            <input type="date" value={v.due_date} min={v.start_date || undefined} onChange={(e) => set("due_date", e.target.value)} />
          </Field>
          <Field label="Planned budget (AED)" hint="Planning figure only. Never revenue or an expense.">
            <input type="number" min="0" step=".01" value={v.budget} onChange={(e) => set("budget", e.target.value)} />
          </Field>
          <Field label="Estimated hours">
            <input type="number" min="0" step=".5" value={v.estimated_hours} onChange={(e) => set("estimated_hours", e.target.value)} />
          </Field>
          <Field label="Priority">
            <select value={v.priority} onChange={(e) => set("priority", e.target.value)}>
              {taskPriorities.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          {!project && (
            <fieldset className="field wide team-pick">
              <legend className="field-label">Team</legend>
              {founders
                .filter((f) => String(f.id) !== v.owner_id)
                .map((f) => (
                  <label key={f.id} className="check-chip">
                    <input
                      type="checkbox"
                      checked={team.includes(f.id)}
                      onChange={(e) => setTeam(e.target.checked ? [...team, f.id] : team.filter((x) => x !== f.id))}
                    />
                    {f.name}
                  </label>
                ))}
              <small className="field-hint">The project lead is always on the team.</small>
            </fieldset>
          )}
          <Field label="Scope and notes" wide>
            <textarea rows={3} maxLength={2000} value={v.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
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
            {busy ? "Saving…" : "Save project"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Create a task (or subtask) in a project. */
export function TaskForm({
  user,
  projects,
  projectId,
  parent,
  members,
  milestones,
  onClose,
  onSaved,
}: {
  user: User;
  projects?: { id: number; name: string }[];
  projectId?: number;
  parent?: Task;
  members: { user_id: number; name: string }[];
  milestones: Milestone[];
  onClose: () => void;
  onSaved: (id: number) => void;
}) {
  const [v, setV] = useState<Record<string, string>>({
    project_id: blank(projectId ?? parent?.project_id ?? ""),
    title: "",
    assignee_id: members.some((m) => m.user_id === user.id) ? String(user.id) : "",
    status: "To do",
    priority: "Normal",
    due: "",
    milestone_id: blank(parent?.milestone_id),
    estimate_hours: "",
    description: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await call<{ id: number }>(
        "/tasks",
        user,
        "POST",
        {
          project_id: Number(v.project_id),
          title: v.title,
          parent_id: parent?.id ?? null,
          assignee_id: v.assignee_id ? Number(v.assignee_id) : null,
          status: v.status,
          priority: v.priority,
          due: orNull(v.due),
          milestone_id: v.milestone_id ? Number(v.milestone_id) : null,
          estimate_hours: orNull(v.estimate_hours),
          description: v.description,
        },
        key.current,
      );
      onSaved(r.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={parent ? "New subtask" : "New task"} onClose={onClose} busy={busy}>
      {parent && <p className="form-intro">Subtask of {parent.title}</p>}
      <form onSubmit={save}>
        <div className="form-grid">
          {projects && (
            <Field label="Project" required wide>
              <select required value={v.project_id} onChange={(e) => set("project_id", e.target.value)}>
                <option value="">Select a project</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label="Task title" required wide>
            <input required maxLength={300} value={v.title} onChange={(e) => set("title", e.target.value)} />
          </Field>
          <Field label="Assignee" hint={members.length ? "Project team members" : "Open the project to assign team members"}>
            <select value={v.assignee_id} onChange={(e) => set("assignee_id", e.target.value)}>
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Deadline">
            <input type="date" value={v.due} onChange={(e) => set("due", e.target.value)} />
          </Field>
          <Field label="Priority">
            <select value={v.priority} onChange={(e) => set("priority", e.target.value)}>
              {taskPriorities.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          <Field label="Task status">
            <select value={v.status} onChange={(e) => set("status", e.target.value)}>
              {taskStatuses.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          {!parent && milestones.length > 0 && (
            <Field label="Milestone">
              <select value={v.milestone_id} onChange={(e) => set("milestone_id", e.target.value)}>
                <option value="">No milestone</option>
                {milestones.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label="Estimate (hours)">
            <input type="number" min="0" step=".5" value={v.estimate_hours} onChange={(e) => set("estimate_hours", e.target.value)} />
          </Field>
          <Field label="Details" wide>
            <textarea rows={3} maxLength={8000} value={v.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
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
            {busy ? "Saving…" : "Save task"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Task detail: edit fields, tick subtasks, comment and attach files. */
export function TaskDetail({
  user,
  taskId,
  members,
  milestones,
  onClose,
  onChanged,
}: {
  user: User;
  taskId: number;
  members: { user_id: number; name: string }[];
  milestones: Milestone[];
  onClose: () => void;
  onChanged: () => void;
}) {
  const [t, setT] = useState<Task>();
  const [tick, setTick] = useState(0);
  const [v, setV] = useState<Record<string, string>>({});
  const [comment, setComment] = useState("");
  const [sub, setSub] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const reload = () => setTick((n) => n + 1);
  useEffect(() => {
    call<Task>("/tasks/" + taskId, user)
      .then((x) => {
        setT(x);
        setV({
          title: x.title,
          status: x.status,
          priority: x.priority,
          assignee_id: blank(x.assignee_id),
          due: blank(x.due),
          milestone_id: blank(x.milestone_id),
          estimate_hours: blank(x.estimate_hours),
          description: blank(x.description),
        });
      })
      .catch((e) => setError((e as Error).message));
  }, [taskId, user, tick]);
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  async function run(fn: () => Promise<unknown>, done = "") {
    setBusy(true);
    setError("");
    setSaved("");
    try {
      await fn();
      setSaved(done);
      reload();
      onChanged();
    } catch (err) {
      setError((err as Error).message);
      reload();
    } finally {
      setBusy(false);
    }
  }
  if (!t)
    return (
      <Modal title="Task" onClose={onClose}>
        {error ? <p className="form-error" role="alert">{error}</p> : <div className="skeleton line" />}
      </Modal>
    );
  const today = dubaiToday();
  return (
    <Modal title={t.ref + " · " + t.title} onClose={onClose} busy={busy} wide>
      <p className="form-intro">
        {t.project_name}
        {t.parent_title ? " · subtask of " + t.parent_title : ""}
        {t.hours_logged ? " · " + t.hours_logged + " h logged" : ""}
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void run(
            () =>
              call("/tasks/" + t.id, user, "PATCH", {
                version: t.version,
                title: v.title,
                status: v.status,
                priority: v.priority,
                assignee_id: v.assignee_id ? Number(v.assignee_id) : null,
                due: orNull(v.due),
                milestone_id: v.milestone_id ? Number(v.milestone_id) : null,
                estimate_hours: orNull(v.estimate_hours),
                description: v.description,
              }),
            "Task saved.",
          );
        }}
      >
        <div className="form-grid">
          <Field label="Task title" required wide>
            <input required maxLength={300} value={v.title} onChange={(e) => set("title", e.target.value)} />
          </Field>
          <Field label="Task status">
            <select value={v.status} onChange={(e) => set("status", e.target.value)}>
              {taskStatuses.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          <Field label="Assignee">
            <select value={v.assignee_id} onChange={(e) => set("assignee_id", e.target.value)}>
              <option value="">Unassigned</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Deadline">
            <input type="date" value={v.due} onChange={(e) => set("due", e.target.value)} />
          </Field>
          <Field label="Priority">
            <select value={v.priority} onChange={(e) => set("priority", e.target.value)}>
              {taskPriorities.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </Field>
          {!t.parent_id && milestones.length > 0 && (
            <Field label="Milestone">
              <select value={v.milestone_id} onChange={(e) => set("milestone_id", e.target.value)}>
                <option value="">No milestone</option>
                {milestones.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label="Estimate (hours)">
            <input type="number" min="0" step=".5" value={v.estimate_hours} onChange={(e) => set("estimate_hours", e.target.value)} />
          </Field>
          <Field label="Details" wide>
            <textarea rows={3} maxLength={8000} value={v.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
        </div>
        <div className="form-actions">
          <button
            type="button"
            className="btn ghost"
            disabled={busy}
            onClick={() => void run(() => call("/tasks/" + t.id, user, "PATCH", { version: t.version, archived: true }).then(onClose), "")}
          >
            Archive task
          </button>
          <button className="btn primary" disabled={busy}>
            Save task
          </button>
        </div>
      </form>
      {(error || saved) && (
        <p className={error ? "form-error" : "form-ok"} role={error ? "alert" : "status"}>
          {error || saved}
        </p>
      )}
      {!t.parent_id && (
        <section className="task-section" aria-label="Subtasks">
          <h3>
            Subtasks <small>{t.subtask_done}/{t.subtask_total}</small>
          </h3>
          <ul className="checklist">
            {t.subtasks?.map((s) => (
              <li key={s.id}>
                <label>
                  <input
                    type="checkbox"
                    checked={s.status === "Done"}
                    disabled={busy}
                    onChange={(e) =>
                      void run(() =>
                        call("/tasks/" + s.id, user, "PATCH", { version: s.version, status: e.target.checked ? "Done" : "To do" }),
                      )
                    }
                  />
                  <span className={s.status === "Done" ? "done" : ""}>{s.title}</span>
                </label>
                <small className={s.due && s.due < today && s.status !== "Done" ? "late-text" : ""}>
                  {s.assignee || "Unassigned"}
                  {s.due ? " · " + dubaiDate(s.due) : ""}
                </small>
              </li>
            ))}
          </ul>
          <form
            className="inline-add"
            onSubmit={(e) => {
              e.preventDefault();
              const title = sub.trim();
              if (!title) return;
              void run(() =>
                call("/tasks", user, "POST", {
                  project_id: t.project_id,
                  parent_id: t.id,
                  title,
                  assignee_id: t.assignee_id,
                }).then(() => setSub("")),
              );
            }}
          >
            <input aria-label="New subtask" placeholder="Add a subtask" maxLength={300} value={sub} onChange={(e) => setSub(e.target.value)} />
            <button className="btn small" disabled={busy || !sub.trim()}>
              <Plus size={14} aria-hidden /> Add
            </button>
          </form>
        </section>
      )}
      <section className="task-section" aria-label="Comments">
        <h3>Comments</h3>
        {!t.comments?.length && <p className="empty-inline">No comments yet.</p>}
        <ul className="comments">
          {t.comments?.map((c) => (
            <li key={c.id}>
              <b>{text(c, "author_name")}</b> <small>{dubaiDate(text(c, "at"))}</small>
              <p>{text(c, "body")}</p>
            </li>
          ))}
        </ul>
        <form
          className="inline-add"
          onSubmit={(e) => {
            e.preventDefault();
            if (!comment.trim()) return;
            void run(() => call("/tasks/" + t.id + "/comments", user, "POST", { body: comment.trim() }).then(() => setComment("")));
          }}
        >
          <textarea aria-label="New comment" rows={2} placeholder="Write a comment" maxLength={4000} value={comment} onChange={(e) => setComment(e.target.value)} />
          <button className="btn small" disabled={busy || !comment.trim()}>
            <Send size={14} aria-hidden /> Comment
          </button>
        </form>
      </section>
      <section className="task-section" aria-label="Task files">
        <h3>Files</h3>
        <ul className="file-list">
          {t.files?.map((f) => (
            <li key={f.id}>
              <a href={"/api/erp/v1/projects/files/" + f.id}>
                <Paperclip size={14} aria-hidden /> {text(f, "name")}
              </a>
            </li>
          ))}
        </ul>
        <label className="btn small file-btn">
          <Paperclip size={14} aria-hidden /> Attach file
          <input
            type="file"
            className="sr-only"
            accept=".txt,.pdf,.png,.jpg,.jpeg"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file)
                void run(
                  () => call("/files?project_id=" + t.project_id + "&task_id=" + t.id, user, "POST", file, undefined, file.name),
                  file.name + " attached.",
                );
            }}
          />
        </label>
        <small className="field-hint"> TXT, PDF, PNG or JPEG up to 1 MiB. Files are scanned before they are stored.</small>
      </section>
    </Modal>
  );
}
