import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ArrowRight, CheckCircle2, Clock3, ListChecks, Send, Trash2, TriangleAlert } from "lucide-react";
import { useShell } from "../shell/Shell";
import { Link } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, recordLink, request, text, type List, type Row } from "../crm/model";
import { call, hours, projectLink, shiftDay, type Delivery, type Project, type Task } from "../projects/api";
import { TaskLoader } from "../projects/ProjectsWorkspace";
import "../projects/projects.css";

type Update = { completed: string; tomorrow: string; blockers: string };
type TeamDay = { day: string; submitted: number; team: number; items: (Row & { missing?: boolean })[] };

export function MyWorkspace() {
  const { user, refreshCrm } = useShell();
  const [d, setD] = useState<Delivery>();
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const [openTask, setOpenTask] = useState<number>();
  const [busy, setBusy] = useState(0);
  const changed = useCallback(() => {
    setTick((n) => n + 1);
    refreshCrm();
  }, [refreshCrm]);
  useEffect(() => {
    call<Delivery>("/overview", user)
      .then(setD)
      .catch((e) => setError((e as Error).message));
  }, [user, tick]);
  const today = dubaiToday();
  async function complete(t: Task) {
    setBusy(t.id);
    try {
      await call("/tasks/" + t.id, user, "PATCH", { version: t.version, status: "Done" });
      changed();
    } catch (e) {
      setError((e as Error).message);
      changed();
    } finally {
      setBusy(0);
    }
  }
  return (
    <div className="page workspace">
      <div className="page-head">
        <div>
          <h1>My Workspace</h1>
          <p>Your tasks, daily update, time and follow-ups for {dubaiDate(today)}.</p>
        </div>
      </div>
      {error && <ErrorState message={error} retry={() => (setError(""), changed())} />}
      {!d ? (
        <div className="metric-grid">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="kpi" />
          ))}
        </div>
      ) : (
        <section className="metric-grid" aria-label="My work">
          <Link href="/admin/projects?view=tasks" className="kpi">
            <span className="kpi-label">
              <ListChecks size={16} aria-hidden /> My open tasks
            </span>
            <strong>{d.my_open}</strong>
            <span className="kpi-sub">{d.my_due_today} due today</span>
          </Link>
          <Link href="/admin/projects?view=tasks&state=overdue" className={"kpi" + (d.my_overdue ? " alert" : "")}>
            <span className="kpi-label">
              <TriangleAlert size={16} aria-hidden /> Overdue
            </span>
            <strong>{d.my_overdue}</strong>
            <span className="kpi-sub">Past their deadline</span>
          </Link>
          <a href="#daily-update" className={"kpi" + (d.my_update_today ? " highlight" : "")}>
            <span className="kpi-label">
              <Send size={16} aria-hidden /> Daily update
            </span>
            <strong>{d.my_update_today ? "Sent" : "Due"}</strong>
            <span className="kpi-sub">
              {d.updates_today} of {d.team_size} founders today
            </span>
          </a>
          <a href="#time-log" className="kpi">
            <span className="kpi-label">
              <Clock3 size={16} aria-hidden /> My hours this week
            </span>
            <strong>{hours(d.my_hours_week)}</strong>
            <span className="kpi-sub">Optional time tracking</span>
          </a>
        </section>
      )}
      <div className="dash-row">
        <Card
          title="My tasks"
          sub="Open tasks assigned to you, earliest deadline first"
          badge={<Badge kind="live">Live</Badge>}
          action={
            <Link href="/admin/projects?view=tasks" className="textlink">
              All my tasks <ArrowRight size={14} />
            </Link>
          }
        >
          {!d ? (
            <Skeleton className="list" />
          ) : !d.my_tasks.length ? (
            <Empty title="No open tasks" text="Tasks assigned to you in any project appear here." />
          ) : (
            <ul className="checklist my-tasks">
              {d.my_tasks.map((t) => {
                const late = !!t.due && t.due < today;
                return (
                  <li key={t.id}>
                    <label>
                      <input
                        type="checkbox"
                        aria-label={"Mark " + t.title + " done"}
                        disabled={busy === t.id}
                        onChange={() => void complete(t)}
                      />
                    </label>
                    <span>
                      <button className="linkish" onClick={() => setOpenTask(t.id)}>
                        {t.title}
                      </button>
                      <small>
                        <Link href={projectLink(t.project_id, "tasks")}>{t.project_name}</Link> · {t.status}
                      </small>
                    </span>
                    <small className={late ? "late-text" : ""}>
                      {t.due ? (late ? "Overdue · " : t.due === today ? "Today · " : "") + dubaiDate(t.due).replace(/ \d{4}$/, "") : "No deadline"}
                    </small>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        <DailyUpdate tick={tick} onSaved={changed} />
      </div>
      <div className="dash-row">
        <TimeLog onSaved={changed} />
        <TeamToday tick={tick} />
      </div>
      <div className="dash-row">
        <CrmFollowups />
        <MyHistory tick={tick} />
      </div>
      {openTask && <TaskLoader id={openTask} onClose={() => setOpenTask(undefined)} onChanged={changed} />}
    </div>
  );
}

/** Three short fields and one button: built to be sent in well under 30 seconds. */
function DailyUpdate({ tick, onSaved }: { tick: number; onSaved: () => void }) {
  const { user } = useShell();
  const today = dubaiToday();
  const [day, setDay] = useState(today);
  const [v, setV] = useState<Update>({ completed: "", tomorrow: "", blockers: "" });
  const [sent, setSent] = useState<Record<string, boolean>>({});
  const [doneToday, setDoneToday] = useState<Task[]>([]);
  const [state, setState] = useState<"" | "saving" | "saved">("");
  const [error, setError] = useState("");
  useEffect(() => {
    call<{ items: (Row & Update)[] }>("/updates/mine?limit=2", user)
      .then((r) => {
        const byDay = Object.fromEntries(r.items.map((x) => [text(x, "day"), x]));
        setSent(Object.fromEntries(Object.keys(byDay).map((k) => [k, true])));
        const mine = byDay[day];
        setV(mine ? { completed: mine.completed, tomorrow: mine.tomorrow, blockers: mine.blockers } : { completed: "", tomorrow: "", blockers: "" });
      })
      .catch(() => undefined);
  }, [user, day]);
  useEffect(() => {
    call<{ items: Task[] }>("/tasks?state=done&size=20&assignee_id=" + user.id, user)
      .then((r) => setDoneToday(r.items.filter((t) => t.completed_at && dubaiDate(t.completed_at).startsWith(dubaiDate(day)))))
      .catch(() => setDoneToday([]));
  }, [user, day, tick]);
  async function save(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    setError("");
    try {
      await call("/updates/" + day, user, "PUT", v);
      setState("saved");
      setSent((s) => ({ ...s, [day]: true }));
      onSaved();
    } catch (err) {
      setError((err as Error).message);
      setState("");
    }
  }
  // Up to six completed tasks not already mentioned, one tap each.
  const suggestions = doneToday
    .filter((t, i, all) => all.findIndex((x) => x.title === t.title) === i && !v.completed.includes(t.title))
    .slice(0, 6);
  const set = (k: keyof Update, value: string) => {
    setV((x) => ({ ...x, [k]: value }));
    setState("");
  };
  return (
    <Card
      title="Daily update"
      sub="Completed today, plan for tomorrow and anything blocking you"
      badge={sent[day] ? <Badge kind="live">Sent</Badge> : <Badge kind="warn">Not sent</Badge>}
      className="daily-update"
    >
      <span id="daily-update" />
      <div className="seg" role="group" aria-label="Update day">
        <button aria-pressed={day === today} onClick={() => setDay(today)}>
          Today
        </button>
        <button aria-pressed={day !== today} onClick={() => setDay(shiftDay(today, -1))}>
          Yesterday
        </button>
      </div>
      <form onSubmit={save} className="update-form">
        <label className="field wide">
          <span className="field-label">Completed</span>
          <textarea rows={2} maxLength={4000} value={v.completed} onChange={(e) => set("completed", e.target.value)} placeholder="What you finished" />
        </label>
        {suggestions.length > 0 && (
          <div className="chips" aria-label="Tasks you completed">
            {suggestions.map((t) => (
              <button
                type="button"
                key={t.id}
                className="chip"
                onClick={() => set("completed", (v.completed ? v.completed.replace(/\s*$/, "") + "\n" : "") + "• " + t.title)}
              >
                + {t.title}
              </button>
            ))}
          </div>
        )}
        <label className="field wide">
          <span className="field-label">Plan for tomorrow</span>
          <textarea rows={2} maxLength={4000} value={v.tomorrow} onChange={(e) => set("tomorrow", e.target.value)} placeholder="What you will work on next" />
        </label>
        <label className="field wide">
          <span className="field-label">Blockers</span>
          <textarea rows={1} maxLength={4000} value={v.blockers} onChange={(e) => set("blockers", e.target.value)} placeholder="Optional: anything slowing you down" />
        </label>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions">
          <span className="muted small" role="status">
            {state === "saved" ? "Update saved. You can revise it until the end of tomorrow." : "Visible to the founders in My Workspace and the weekly report."}
          </span>
          <button className="btn primary" disabled={state === "saving" || !(v.completed.trim() || v.tomorrow.trim())}>
            <Send size={15} aria-hidden /> {sent[day] ? "Update" : "Send update"}
          </button>
        </div>
      </form>
    </Card>
  );
}

function TimeLog({ onSaved }: { onSaved: () => void }) {
  const { user } = useShell();
  const today = dubaiToday();
  const [entries, setEntries] = useState<{ items: Row[]; minutes: number }>();
  const [v, setV] = useState({ project_id: "", task_id: "", day: today, hours: "", minutes: "", note: "" });
  const [tasks, setTasks] = useState<Task[]>([]);
  const [tick, setTick] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [mine, setMine] = useState<Project[]>();
  useEffect(() => {
    call<{ items: Project[] }>("?status=open&size=100&member_id=" + user.id, user)
      .then((r) => setMine(r.items))
      .catch(() => setMine([]));
  }, [user]);
  useEffect(() => {
    call<{ items: Row[]; minutes: number }>("/time", user).then(setEntries).catch(() => setEntries({ items: [], minutes: 0 }));
  }, [user, tick]);
  useEffect(() => {
    if (!v.project_id) return setTasks([]);
    call<{ items: Task[] }>("/tasks?state=open&size=100&project_id=" + v.project_id, user)
      .then((r) => setTasks(r.items))
      .catch(() => setTasks([]));
  }, [v.project_id, user]);
  const set = (k: keyof typeof v, value: string) => setV((x) => ({ ...x, [k]: value }));
  async function save(e: FormEvent) {
    e.preventDefault();
    const minutes = Math.round(Number(v.hours || 0) * 60 + Number(v.minutes || 0));
    setBusy(true);
    setError("");
    try {
      await call("/time", user, "POST", {
        project_id: Number(v.project_id),
        task_id: v.task_id ? Number(v.task_id) : null,
        day: v.day,
        minutes,
        note: v.note,
      });
      setV((x) => ({ ...x, hours: "", minutes: "", note: "" }));
      setTick((n) => n + 1);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function remove(id: number) {
    setBusy(true);
    try {
      await call("/time/" + id, user, "DELETE");
      setTick((n) => n + 1);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title="Log time" sub="Optional. Effort feeds weekly reports and profitability preparation." badge={<Badge kind="live">Live</Badge>}>
      <span id="time-log" />
      {!mine ? (
        <Skeleton className="list" />
      ) : !mine.length ? (
        <p className="empty-inline">Join an active project to log time against it.</p>
      ) : (
        <form onSubmit={save} className="form-grid compact-grid">
          <label className="field">
            <span className="field-label">Project *</span>
            <select required value={v.project_id} onChange={(e) => setV((x) => ({ ...x, project_id: e.target.value, task_id: "" }))}>
              <option value="">Select a project</option>
              {mine.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">Task</span>
            <select value={v.task_id} onChange={(e) => set("task_id", e.target.value)} disabled={!v.project_id}>
              <option value="">Whole project</option>
              {tasks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span className="field-label">Day</span>
            <input type="date" required max={today} min={shiftDay(today, -30)} value={v.day} onChange={(e) => set("day", e.target.value)} />
          </label>
          <div className="field duration">
            <span className="field-label">Duration *</span>
            <span className="duration-inputs">
              <input aria-label="Hours" type="number" min="0" max="24" step="1" placeholder="h" value={v.hours} onChange={(e) => set("hours", e.target.value)} />
              <input aria-label="Minutes" type="number" min="0" max="59" step="5" placeholder="min" value={v.minutes} onChange={(e) => set("minutes", e.target.value)} />
            </span>
          </div>
          <label className="field wide">
            <span className="field-label">Note</span>
            <input maxLength={500} value={v.note} onChange={(e) => set("note", e.target.value)} />
          </label>
          {error && (
            <p className="form-error wide" role="alert">
              {error}
            </p>
          )}
          <div className="form-actions wide">
            <button className="btn primary" disabled={busy || !v.project_id || !(Number(v.hours) || Number(v.minutes))}>
              <Clock3 size={15} aria-hidden /> Log time
            </button>
          </div>
        </form>
      )}
      <h3 className="sub-head">
        This week · {entries ? hours(Math.round((entries.minutes / 60) * 100) / 100) : "…"}
      </h3>
      {entries && !entries.items.length && <p className="empty-inline">No time logged this week.</p>}
      <ul className="time-list">
        {entries?.items.map((r) => (
          <li key={r.id}>
            <span>
              <b>
                {Math.floor(Number(r.minutes) / 60)}h {String(Number(r.minutes) % 60).padStart(2, "0")}m
              </b>{" "}
              {text(r, "project_name")}
              {text(r, "task_title") ? " · " + text(r, "task_title") : ""}
              <small>
                {dubaiDate(text(r, "day"))}
                {text(r, "note") ? " · " + text(r, "note") : ""}
              </small>
            </span>
            <button className="icon-btn ghost" aria-label={"Remove time entry on " + dubaiDate(text(r, "day"))} disabled={busy} onClick={() => void remove(r.id)}>
              <Trash2 size={15} />
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function TeamToday({ tick }: { tick: number }) {
  const { user } = useShell();
  const [d, setD] = useState<TeamDay>();
  useEffect(() => {
    call<TeamDay>("/updates", user).then(setD).catch(() => undefined);
  }, [user, tick]);
  return (
    <Card
      title="Team updates today"
      sub={d ? d.submitted + " of " + d.team + " founders have sent their update" : ""}
      badge={<Badge kind="live">Live</Badge>}
      action={
        <Link href="/admin/projects?view=report" className="textlink">
          Weekly report <ArrowRight size={14} />
        </Link>
      }
    >
      {!d ? (
        <Skeleton className="list" />
      ) : (
        <ul className="team-updates">
          {d.items.map((r) => (
            <li key={String(r.user_id)} className={r.missing ? "missing" : ""}>
              <b>
                {r.missing ? <Clock3 size={14} aria-hidden /> : <CheckCircle2 size={14} aria-hidden />} {text(r, "name")}
              </b>
              {r.missing ? (
                <small>No update yet</small>
              ) : (
                <>
                  {text(r, "completed") && <p>Done: {text(r, "completed")}</p>}
                  {text(r, "tomorrow") && <p>Next: {text(r, "tomorrow")}</p>}
                  {text(r, "blockers") && <p className="late-text">Blocker: {text(r, "blockers")}</p>}
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function MyHistory({ tick }: { tick: number }) {
  const { user } = useShell();
  const [items, setItems] = useState<(Row & Update)[]>();
  useEffect(() => {
    call<{ items: (Row & Update)[] }>("/updates/mine?limit=7", user).then((r) => setItems(r.items)).catch(() => setItems([]));
  }, [user, tick]);
  return (
    <Card title="My recent updates" sub="Last seven daily updates">
      {!items ? (
        <Skeleton className="list" />
      ) : !items.length ? (
        <p className="empty-inline">You have not sent a daily update yet.</p>
      ) : (
        <ul className="team-updates">
          {items.map((r) => (
            <li key={r.id}>
              <b>{dubaiDate(text(r, "day"))}</b>
              {r.completed && <p>Done: {r.completed}</p>}
              {r.tomorrow && <p>Next: {r.tomorrow}</p>}
              {r.blockers && <p className="late-text">Blocker: {r.blockers}</p>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function CrmFollowups() {
  const { user } = useShell();
  const [items, setItems] = useState<List>();
  useEffect(() => {
    request<List>("followups?state=open&size=8&owner_id=" + user.id, user)
      .then(setItems)
      .catch(() => setItems({ items: [], total: 0 }));
  }, [user]);
  const today = dubaiToday();
  return (
    <Card
      title="My CRM follow-ups"
      badge={<Badge kind="live">Live</Badge>}
      action={
        <Link href="/admin/crm?view=followups&mine=1" className="textlink">
          Manage <ArrowRight size={14} />
        </Link>
      }
    >
      {!items ? (
        <Skeleton className="list" />
      ) : !items.items.length ? (
        <Empty title="No open follow-ups" text="Scheduled follow-ups assigned to you appear here." />
      ) : (
        <ul className="agenda">
          {items.items.map((r) => {
            const late = text(r, "due") < today;
            return (
              <li key={r.id}>
                <span className={"date-chip" + (late ? " late" : "")}>{dubaiDate(text(r, "due")).replace(/ \d{4}$/, "")}</span>
                <span>
                  <b>{text(r, "subject")}</b>
                  <small>
                    {r.lead_id ? (
                      <Link href={recordLink("lead", Number(r.lead_id))}>{text(r, "lead_name")}</Link>
                    ) : r.client_id ? (
                      <Link href={recordLink("client", Number(r.client_id))}>{text(r, "client_name")}</Link>
                    ) : (
                      "Internal reminder"
                    )}
                    {late ? " · overdue" : ""}
                  </small>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
