import { useEffect, useMemo, useState } from "react";
import { Download, Search } from "lucide-react";
import { useShell } from "../shell/Shell";
import { navigate, useLocation } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, type Row } from "../crm/model";
import { Field } from "../finance/Forms";
import { aed } from "../finance/api";
import type { User } from "../data";
import { rep } from "../billing/api";
import "../finance/finance.css";
import "../billing/billing.css";

type Entry = { key: string; group: string; title: string; needs: "range" | "as_of" | "week"; about: string };
type Card_ = { label: string; value: string; kind: string; note: string };
type Section = { title: string; header: string[]; rows: string[][]; numeric: number[] };
type Report = { key: string; title: string; group: string; period: Record<string, string | null>; summary: Card_[]; sections: Section[]; notes?: string[] | string };
type TimelineItem = { at: string; source: string; kind: string; summary: string; actor: string; ref: { type: string; id: number } };
function refHref(r: TimelineItem["ref"]) {
  const m: Record<string, string> = { lead: "/admin/crm?lead=", client: "/admin/crm?client=", project: "/admin/projects?project=", quotation: "/admin/quotations?doc=", invoice: "/admin/invoices?doc=", receipt: "/admin/invoices?doc=", credit_note: "/admin/invoices?doc=", finance: "/admin/accounts?event=" };
  return m[r.type] ? m[r.type] + r.id : undefined;
}

const monthStart = () => dubaiToday().slice(0, 8) + "01";
function figure(c: Card_) {
  if (c.kind === "money") return "AED " + aed(c.value);
  if (c.kind === "percent") return c.value + "%";
  return c.value;
}
function cell(v: string) {
  return /^-?\d+\.\d{2}$/.test(v) ? aed(v) : v;
}

export function Reports() {
  const { user } = useShell();
  const loc = useLocation();
  const params = new URLSearchParams(loc.split("?")[1] || "");
  const key = params.get("report") || "";
  const [catalog, setCatalog] = useState<Entry[]>();
  const [error, setError] = useState("");
  useEffect(() => {
    if (!user.founder) return setCatalog([]);
    rep<Entry[]>("/catalog", user).then(setCatalog).catch((e) => setError((e as Error).message));
  }, [user]);
  const groups = useMemo(() => {
    const g: Record<string, Entry[]> = {};
    for (const c of catalog || []) (g[c.group] ||= []).push(c);
    return g;
  }, [catalog]);
  const selected = catalog?.find((c) => c.key === key);
  return (
    <div className="page finance reports">
      <div className="page-head">
        <div>
          <h1>Reports &amp; Analytics</h1>
          <p>Every figure comes from MySQL records: posted journals, issued documents, CRM and delivery data. Pipeline estimates, budgets, invoiced amounts, recognized revenue and cash are always shown separately.</p>
        </div>
      </div>
      {!user.founder && <p className="muted small" role="note">The financial and sales reports are available to founders. Your delivery exports are below.</p>}
      {error ? (
        <ErrorState message={error} />
      ) : !catalog ? (
        <Skeleton className="list" />
      ) : (
        <>
          <div className="toolbar" hidden={!user.founder}>
            <span className="seg" role="group" aria-label="Report views">
              <button aria-pressed={key !== "timeline"} onClick={() => navigate(key === "timeline" ? "/admin/reports" : location.pathname + location.search)}>Reports</button>
              <button aria-pressed={key === "timeline"} onClick={() => navigate("/admin/reports?report=timeline")}>Client &amp; project timeline</button>
            </span>
          </div>
          {key === "timeline" ? (
            <TimelinePicker user={user} />
          ) : (
            <>
              <div className="report-grid" role="list" aria-label="Report catalogue">
                {Object.entries(groups).map(([g, items]) =>
                  items.map((c) => (
                    <button role="listitem" key={c.key} className="report-tile" aria-pressed={c.key === key} onClick={() => navigate("/admin/reports?report=" + c.key)}>
                      <small>{g}</small>
                      <b>{c.title}</b>
                      <small>{c.about}</small>
                    </button>
                  )),
                )}
              </div>
              {selected ? <RunReport entry={selected} user={user} /> : <p className="muted">Choose a report above. Exports to CSV, Excel and PDF use the same figures and filters as the screen.</p>}
              <p className="card-note">Exports apply your permissions on the server, are recorded in the audit log and neutralise spreadsheet formulas. Planned budgets are estimates, never revenue or expenses.</p>
              <Card title="Operational exports" sub="CRM and delivery lists" badge={<Badge kind="live">Live</Badge>}>
                <ul className="export-list">
                  {[
                    ["Leads (CSV)", "/api/erp/v1/crm/leads.csv"],
                    ["Clients (CSV)", "/api/erp/v1/crm/clients.csv"],
                    ["CRM activity (CSV)", "/api/erp/v1/crm/activity.csv"],
                    ["Projects (CSV)", "/api/erp/v1/projects/projects.csv"],
                    ["Tasks (CSV)", "/api/erp/v1/projects/tasks.csv?state=all"],
                    ["Transactions (CSV)", "/api/erp/v1/finance/events.csv"],
                    ["Subscriptions (CSV)", "/api/erp/v1/finance/subscriptions.csv"],
                  ]
                    .filter(([, href]) => user.founder || href.includes("/projects/"))
                    .map(([label, href]) => (
                    <li key={href}>
                      <span><b>{label}</b></span>
                      <a className="btn" href={href} download><Download size={16} aria-hidden /> Download</a>
                    </li>
                  ))}
                </ul>
              </Card>
            </>
          )}
        </>
      )}
    </div>
  );
}

function RunReport({ entry, user }: { entry: Entry; user: User }) {
  const [start, setStart] = useState(monthStart());
  const [end, setEnd] = useState(dubaiToday());
  const [asOf, setAsOf] = useState(dubaiToday());
  const [q, setQ] = useState("");
  const [needle, setNeedle] = useState("");
  const [data, setData] = useState<Report>();
  const [error, setError] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setNeedle(q), 300);
    return () => clearTimeout(t);
  }, [q]);
  const query = useMemo(() => {
    const p = new URLSearchParams();
    if (entry.needs === "range") {
      p.set("start", start);
      p.set("end", end);
      p.set("as_of", end);
    } else if (entry.needs === "week") {
      p.set("start", start);
      p.set("end", end);
    } else p.set("as_of", asOf);
    if (needle) p.set("q", needle);
    return p.toString();
  }, [entry.needs, start, end, asOf, needle]);
  useEffect(() => {
    setData(undefined);
    setError("");
    if (entry.needs !== "as_of" && start > end) return setError("The start date is after the end date.");
    rep<Report>(`/run/${entry.key}?${query}`, user).then(setData).catch((e) => setError((e as Error).message));
  }, [entry.key, entry.needs, query, user, start, end]);
  const exp = (format: string) => `/api/erp/v1/reports/export/${entry.key}?format=${format}&${query}`;
  return (
    <Card title={entry.title} sub={entry.about} badge={<Badge kind="live">Live</Badge>} action={
      <span className="head-actions">
        {["csv", "xlsx", "pdf"].map((f) => (
          <a key={f} className="btn ghost" href={exp(f)} download>
            <Download size={15} aria-hidden /> {f === "xlsx" ? "Excel" : f.toUpperCase()}
          </a>
        ))}
      </span>
    }>
      <div className="report-filters">
        {entry.needs === "as_of" ? (
          <Field label="As of"><input type="date" value={asOf} max={dubaiToday()} onChange={(e) => setAsOf(e.target.value)} /></Field>
        ) : (
          <>
            <Field label="From"><input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
            <Field label="To"><input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
          </>
        )}
        <label className="search-box">
          <Search size={15} aria-hidden />
          <input type="search" placeholder="Search within this report" aria-label="Search within report" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      {error ? (
        <ErrorState message={error} />
      ) : !data ? (
        <Skeleton className="list" />
      ) : (
        <>
          <p className="muted small">AED · Asia/Dubai · {data.period.start ? `${dubaiDate(data.period.start)} to ${dubaiDate(data.period.end || "")}` : data.period.end ? `as of ${dubaiDate(data.period.end)}` : ""}</p>
          {data.summary.length > 0 && (
            <section className="metric-grid" aria-label="Summary">
              {data.summary.map((c) => (
                <div className="kpi" key={c.label}>
                  <span className="kpi-label">{c.label}</span>
                  <strong>{figure(c)}</strong>
                  {c.note && <span className="kpi-sub">{c.note}</span>}
                </div>
              ))}
            </section>
          )}
          {data.sections.map((s) => (
            <div key={s.title} className="table-scroll">
              <table className="data">
                <caption className="caption">{s.title}</caption>
                {s.header.length > 0 && (
                  <thead>
                    <tr>{s.header.map((h, i) => <th key={i} className={s.numeric.includes(i) ? "numeric" : ""}>{h}</th>)}</tr>
                  </thead>
                )}
                <tbody>
                  {s.rows.length === 0 ? (
                    <tr><td colSpan={Math.max(1, s.header.length)} className="muted">Nothing to show for this period.</td></tr>
                  ) : (
                    s.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={s.numeric.includes(j) ? "numeric" : ""}>{cell(c)}</td>)}</tr>)
                  )}
                </tbody>
              </table>
            </div>
          ))}
          {data.notes && (Array.isArray(data.notes) ? data.notes : [data.notes]).map((n) => <p key={n} className="muted small">{n}</p>)}
        </>
      )}
    </Card>
  );
}

function TimelinePicker({ user }: { user: User }) {
  const [clients, setClients] = useState<Row[]>([]);
  const [projects, setProjects] = useState<Row[]>([]);
  const [kind, setKind] = useState<"client_id" | "project_id">("client_id");
  const [id, setId] = useState("");
  useEffect(() => {
    fetch("/api/erp/v1/crm/clients?size=100").then((r) => (r.ok ? r.json() : { items: [] })).then((r) => setClients(r.items)).catch(() => undefined);
    fetch("/api/erp/v1/projects?size=100").then((r) => (r.ok ? r.json() : { items: [] })).then((r) => setProjects(r.items)).catch(() => undefined);
  }, []);
  const options = kind === "client_id" ? clients : projects;
  return (
    <Card title="Unified timeline" sub="CRM, meetings, project updates, documents and finance in one dated sequence" badge={<Badge kind="live">Live</Badge>}>
      <div className="report-filters">
        <Field label="Show timeline for">
          <select value={kind} onChange={(e) => { setKind(e.target.value as "client_id"); setId(""); }}>
            <option value="client_id">Client</option>
            <option value="project_id">Project</option>
          </select>
        </Field>
        <Field label={kind === "client_id" ? "Client" : "Project"}>
          <select value={id} onChange={(e) => setId(e.target.value)}>
            <option value="">Choose…</option>
            {options.map((o) => <option key={o.id} value={o.id}>{String(o.name)}</option>)}
          </select>
        </Field>
      </div>
      {id ? <Timeline user={user} by={kind} id={Number(id)} /> : <Empty title="Choose a client or project" />}
    </Card>
  );
}

const sources: [string, string][] = [["", "All"], ["crm", "CRM"], ["meeting", "Meetings"], ["project", "Projects"], ["document", "Documents"], ["finance", "Finance"]];

/** Dated sequence of everything that happened for a client, project or lead. */
export function Timeline({ user, by, id }: { user: User; by: "client_id" | "project_id" | "lead_id"; id: number }) {
  const [items, setItems] = useState<TimelineItem[]>();
  const [source, setSource] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    setItems(undefined);
    setError("");
    rep<{ items: TimelineItem[] }>(`/timeline?${by}=${id}${source ? "&source=" + source : ""}`, user)
      .then((r) => setItems(r.items))
      .catch((e) => setError((e as Error).message));
  }, [user, by, id, source]);
  return (
    <div className="timeline-box">
      <span className="seg" role="group" aria-label="Timeline source">
        {sources.map(([k, l]) => <button key={k} aria-pressed={source === k} onClick={() => setSource(k)}>{l}</button>)}
      </span>
      {error ? <ErrorState message={error} /> : !items ? <Skeleton className="list" /> : !items.length ? <Empty title="Nothing recorded yet" /> : (
        <ol className="timeline" aria-label="Timeline">
          {items.map((i, n) => {
            const href = refHref(i.ref);
            return (
              <li key={n}>
                <time dateTime={i.at}>{dubaiDate(i.at)}</time>
                <span>
                  <b>{href ? <a href={href} onClick={(e) => { e.preventDefault(); navigate(href); }}>{i.summary}</a> : i.summary}</b>
                  <small className="muted block-sm">{i.source}{i.actor ? " · " + i.actor : ""}</small>
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}
