import { useEffect, useMemo, useState } from "react";
import {
  Columns3,
  Table2,
  Plus,
  Download,
  Search,
  ChevronLeft,
  ChevronRight,
  Paperclip,
  ArrowLeft,
  TriangleAlert,
  CircleCheck,
  Circle,
  Mail,
  Phone,
  Globe,
  MapPin,
  Users,
  Target,
  TrendingUp,
  Trophy,
  CircleX,
  Percent,
  CalendarClock,
  Sparkles,
  Filter,
  X,
} from "lucide-react";
import { amount } from "../data";
import { useShell } from "../shell/Shell";
import { Link, navigate, useLocation } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { Editor, type Action } from "./Editor";
import { Board } from "./Board";
import {
  children,
  dubaiDate,
  dubaiToday,
  eventLabel,
  initials,
  openStages,
  priorities,
  recordLink,
  request,
  stages,
  text,
  type List,
  type Row,
  type Summary,
} from "./model";

const views = [
  ["overview", "Overview"],
  ["pipeline", "Pipeline"],
  ["leads", "Leads"],
  ["clients", "Clients"],
  ["enquiries", "Enquiries"],
  ["meetings", "Meetings"],
  ["followups", "Follow-ups"],
  ["activity", "Activity"],
] as const;
type View = (typeof views)[number][0];
const endpoint: Record<View, string> = {
  overview: "",
  pipeline: "leads",
  leads: "leads",
  clients: "clients",
  enquiries: "enquiries",
  meetings: "meetings",
  followups: "followups",
  activity: "activity",
};
const createMap: Record<string, Action> = {
  lead: "New lead",
  client: "New client",
  enquiry: "New enquiry",
  meeting: "Record meeting",
  followup: "Schedule follow-up",
};
const LEAD_FILTERS = ["q", "owner_id", "stage", "priority", "source", "date_from", "date_to", "archived"];
const timelineKinds: [string, string][] = [
  ["all", "All"],
  ["stage", "Stage"],
  ["meeting", "Meetings"],
  ["enquiry", "Enquiries"],
  ["followup", "Follow-ups"],
  ["communication", "Notes"],
  ["file", "Documents"],
];

function Timeline({ items, limit }: { items: Row[]; limit?: number }) {
  const shown = limit ? items.slice(0, limit) : items;
  if (!items.length) return <p className="empty-inline">No activity recorded yet.</p>;
  return (
    <ol className="timeline">
      {shown.map((r) => {
        const kind = text(r, "kind");
        const changes = (r.changes || {}) as Record<string, unknown>;
        return (
          <li key={r.id} className={"tl-" + kind.split(".")[0]}>
            <i aria-hidden />
            <div>
              <b>{eventLabel(kind)}</b>
              <p>{text(r, "summary")}</p>
              {kind === "stage.changed" && changes.reason ? (
                <p className="muted">Reason: {String(changes.reason)}</p>
              ) : null}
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

function Pager({
  page,
  total,
  size,
  set,
}: {
  page: number;
  total: number;
  size: number;
  set: (n: number) => void;
}) {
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

function OverviewView({ s, days, setDays }: { s: Summary; days: number; setDays: (n: number) => void }) {
  const maxStage = Math.max(1, ...s.pipeline.map((p) => p.count));
  const sourceTotal = s.sources.reduce((a, b) => a + b.count, 0);
  const today = dubaiToday();
  const metrics: [string, string | number, string, typeof Users, string][] = [
    ["Total leads", s.total, "All unarchived leads", Users, "/admin/crm?view=leads"],
    ["New leads", s.new, "Created " + s.period.label.toLowerCase(), Sparkles, "/admin/crm?view=leads"],
    ["Active opportunities", s.active, "Open stages, New to Negotiation", Target, "/admin/crm?view=pipeline"],
    ["Pipeline value", "AED " + amount(s.pipeline_value), "Open estimates · not revenue", TrendingUp, "/admin/crm?view=pipeline"],
    ["Won", s.won, s.won_period + " won " + s.period.label.toLowerCase(), Trophy, "/admin/crm?view=leads&stage=Won"],
    ["Lost", s.lost, s.lost_period + " lost " + s.period.label.toLowerCase(), CircleX, "/admin/crm?view=leads&stage=Lost"],
    [
      "Conversion rate",
      s.conversion === null ? "—" : s.conversion + "%",
      s.cohort ? s.cohort_won + " of " + s.cohort + " new leads won" : "No leads in period",
      Percent,
      "/admin/crm?view=leads",
    ],
    [
      "Follow-ups",
      s.upcoming,
      s.overdue + " overdue · " + s.upcoming + " due in 7 days",
      CalendarClock,
      "/admin/crm?view=followups",
    ],
  ];
  return (
    <>
      <div className="section-bar">
        <p className="muted">
          Live figures from CRM records · {dubaiDate(s.period.start)} – {dubaiDate(s.period.end)} (Dubai)
        </p>
        <label className="period-select">
          <span className="sr-only">Reporting period</span>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
            <option value={365}>Last 12 months</option>
          </select>
        </label>
      </div>
      <section className="metric-grid" aria-label="CRM metrics">
        {metrics.map(([label, value, note, Icon, href], i) => (
          <Link key={label} href={href} className={"kpi" + (i === 3 ? " highlight" : "") + (label === "Follow-ups" && s.overdue ? " alert" : "")}>
            <span className="kpi-label">
              <Icon size={16} aria-hidden /> {label}
            </span>
            <strong>{value}</strong>
            <span className="kpi-sub">{note}</span>
          </Link>
        ))}
      </section>
      <div className="crm-grid">
        <Card title="Sales pipeline" sub="Current open and closed leads by stage" action={<Link href="/admin/crm?view=pipeline" className="textlink">Open board</Link>}>
          <ul className="stage-bars">
            {s.pipeline.map((p) => (
              <li key={p.stage}>
                <span className="stage-name">{p.stage}</span>
                <span className="bar" aria-hidden>
                  <i className={p.stage === "Lost" ? "lost" : ""} style={{ width: (100 * p.count) / maxStage + "%" }} />
                </span>
                <b>{p.count}</b>
                <small>AED {amount(p.value)}</small>
              </li>
            ))}
          </ul>
          <p className="card-note">
            Pipeline value sums estimates on open, unarchived leads
            {s.missing_estimates ? "; " + s.missing_estimates + " open leads have no estimate" : ""}. Win rate (won ÷ closed):{" "}
            {s.win_rate === null ? "—" : s.win_rate + "%"}.
          </p>
        </Card>
        <Card title="Lead sources" sub="Unarchived leads by recorded source">
          {!sourceTotal ? (
            <Empty title="No leads yet" />
          ) : (
            <ul className="share-list">
              {s.sources.map((r) => (
                <li key={r.name}>
                  <span>{r.name || "Unspecified"}</span>
                  <span className="bar" aria-hidden>
                    <i style={{ width: (100 * r.count) / sourceTotal + "%" }} />
                  </span>
                  <b>{r.count}</b>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Lead ownership" sub="Open leads, estimates and wins by founder">
          <div className="table-scroll">
            <table className="data compact">
              <thead>
                <tr>
                  <th>Founder</th>
                  <th className="num">Open</th>
                  <th className="num">Value · AED</th>
                  <th className="num">Won</th>
                </tr>
              </thead>
              <tbody>
                {s.owners.map((o) => (
                  <tr key={o.id}>
                    <td>
                      <Link href={"/admin/crm?view=leads&owner_id=" + o.id} className="with-icon">
                        <span className="mini-avatar" aria-hidden>{initials(o.name)}</span>
                        {o.name}
                      </Link>
                    </td>
                    <td className="num">{o.count}</td>
                    <td className="num">{amount(o.value)}</td>
                    <td className="num">{o.won}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Follow-ups due" sub="Company-wide · overdue and next 7 days" action={<Link href="/admin/crm?view=followups" className="textlink">All</Link>}>
          {!s.due_company.length ? (
            <p className="empty-inline">Nothing due this week.</p>
          ) : (
            <ul className="agenda">
              {s.due_company.map((r) => {
                const late = text(r, "due") < today;
                return (
                  <li key={r.id}>
                    <span className={"date-chip" + (late ? " late" : "")}>
                      {late && <TriangleAlert size={12} aria-hidden />}
                      {dubaiDate(text(r, "due")).replace(/ \d{4}$/, "")}
                    </span>
                    <span>
                      <b>{text(r, "subject")}</b>
                      <small>
                        {text(r, "lead_name") || text(r, "client_name") || "Internal"} · {text(r, "owner")}
                      </small>
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        <Card title="Lost reasons" sub="Currently lost leads">
          {!s.lost_reasons.length ? (
            <p className="empty-inline">No lost opportunities.</p>
          ) : (
            <ul className="share-list">
              {s.lost_reasons.map((r) => (
                <li key={r.name}>
                  <span>{r.name || "Not recorded"}</span>
                  <b>{r.count}</b>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Recent CRM activity" action={<Link href="/admin/crm?view=activity" className="textlink">View all</Link>}>
          <Timeline items={s.activity} limit={6} />
        </Card>
      </div>
    </>
  );
}

export function CrmWorkspace() {
  const { user, refreshCrm } = useShell();
  const loc = useLocation();
  const params = useMemo(() => new URLSearchParams(loc.split("?")[1] || ""), [loc]);
  const view = (views.find((v) => v[0] === params.get("view"))?.[0] || "overview") as View;
  const leadId = Number(params.get("lead")) || 0;
  const clientId = Number(params.get("client")) || 0;
  const profileKind = leadId ? "lead" : clientId ? "client" : "";
  const profileId = leadId || clientId;
  const [days, setDays] = useState(30);
  const [s, setStats] = useState<Summary>();
  const [detail, setDetail] = useState<Row>();
  const [list, setList] = useState<List>();
  const [page, setPage] = useState(1);
  const [tick, setTick] = useState(0);
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"board" | "list">("board");
  const [tlKind, setTlKind] = useState("all");
  const [filters, setFilters] = useState<Record<string, string>>({});
  const [followState, setFollowState] = useState("open");
  const [editor, setEditor] = useState<{ action: Action; row?: Row; kind?: string; stage?: string }>();
  const changed = () => {
    setTick((n) => n + 1);
    refreshCrm();
  };
  // Seed filters from the URL whenever the view changes (drill-through links).
  useEffect(() => {
    const seeded: Record<string, string> = {};
    for (const k of LEAD_FILTERS) if (params.get(k)) seeded[k] = params.get(k)!;
    if (params.get("mine")) seeded.owner_id = String(user.id);
    setFilters(seeded);
    setPage(1);
    setFollowState("open");
    setList(undefined);
    setTlKind("all");
  }, [view, profileId]);
  // Global Create menu deep links: /admin/crm?create=lead
  useEffect(() => {
    const c = params.get("create");
    if (c && createMap[c]) {
      setEditor({ action: createMap[c] });
      params.delete("create");
      navigate("/admin/crm" + (params.toString() ? "?" + params : ""), true);
    }
  }, [params]);
  const query = new URLSearchParams(
    Object.entries({
      ...filters,
      ...(view === "followups" ? { state: followState } : {}),
    }).filter(([k, v]) => v && (view === "pipeline" || view === "leads" || k === "q" || k === "owner_id" || k === "state")),
  ).toString();
  useEffect(() => {
    let live = true;
    setError("");
    async function load() {
      try {
        const res = await request<Summary>("overview?days=" + days, user);
        if (!live) return;
        setStats(res);
        if (profileId) {
          const r = await request<Row>((profileKind === "lead" ? "leads/" : "clients/") + profileId, user);
          if (live) setDetail(r);
        } else if (view !== "overview") {
          const size = view === "pipeline" && mode === "board" ? 100 : 25;
          const result = await request<List>(
            endpoint[view] + "?page=" + (view === "pipeline" && mode === "board" ? 1 : page) + "&size=" + size + "&" + query,
            user,
          );
          if (live) setList(result);
        }
      } catch (e) {
        if (live) setError((e as Error).message);
      }
    }
    void load();
    return () => {
      live = false;
    };
  }, [profileId, profileKind, view, user, page, query, tick, days, mode]);
  const show = (action: Action, row?: Row, kind?: string, stage?: string) => {
    setMessage(undefined);
    setEditor({ action, row, kind, stage });
  };
  function saved(r: Row) {
    const old = editor;
    setEditor(undefined);
    changed();
    setMessage({ text: (old?.action || "Change") + " saved." });
    if (old?.action === "New lead") navigate(recordLink("lead", r.id));
    if (old?.action === "New client") navigate(recordLink("client", r.id));
    if (old?.action === "Convert lead") navigate(recordLink("client", Number(r.client_id)));
    if (old?.action === "Archive lead") navigate("/admin/crm?view=pipeline");
  }
  async function revise(kind: "enquiries" | "meetings", id: number) {
    try {
      const row = await request<Row>(kind + "/" + id, user);
      show(kind === "enquiries" ? "Edit enquiry" : "Edit meeting", row);
    } catch (e) {
      setError((e as Error).message);
    }
  }
  async function toggle(r: Row) {
    try {
      await request("followups/" + r.id, user, "PATCH", { done: !r.done });
      setMessage({ text: r.done ? "Follow-up reopened." : "Follow-up completed." });
      changed();
    } catch (e) {
      setMessage({ text: (e as Error).message, error: true });
    }
  }
  const filter = (k: string, v: string) => {
    setPage(1);
    setFilters((f) => ({ ...f, [k]: v }));
  };
  const founder = (id: unknown) => s?.founders.find((f) => f.id === id)?.name || "Unassigned";
  const today = dubaiToday();
  const select = (k: string, label: string, values: [string, string][]) => (
    <select aria-label={label} value={filters[k] || ""} onChange={(e) => filter(k, e.target.value)}>
      <option value="">{label}</option>
      {values.map(([v, l]) => (
        <option key={v} value={v}>
          {l}
        </option>
      ))}
    </select>
  );
  const ownerOptions: [string, string][] = (s?.founders || []).map((f) => [String(f.id), f.name]);
  const activeFilters = Object.entries(filters).filter(([, v]) => v).length;

  function followList(items: Row[], compact = false) {
    if (!items.length) return <Empty title="No follow-ups in this view" text="Schedule one from a lead, client or the Create menu." />;
    return (
      <ul className="follow-list">
        {items.map((r) => {
          const late = !r.done && text(r, "due") < today;
          return (
            <li key={r.id} className={r.done ? "done" : ""}>
              <button
                className="check"
                aria-label={(r.done ? "Reopen: " : "Mark complete: ") + text(r, "subject")}
                aria-pressed={!!r.done}
                onClick={() => void toggle(r)}
              >
                {r.done ? <CircleCheck size={19} /> : <Circle size={19} />}
              </button>
              <span className="follow-main">
                <b>{text(r, "subject")}</b>
                <small>
                  {!compact &&
                    (r.lead_id ? (
                      <Link href={recordLink("lead", Number(r.lead_id))}>{text(r, "lead_name")}</Link>
                    ) : r.client_id ? (
                      <Link href={recordLink("client", Number(r.client_id))}>{text(r, "client_name")}</Link>
                    ) : (
                      "Internal reminder"
                    ))}
                  {!compact && " · "}
                  {founder(r.owner_id)}
                </small>
              </span>
              <span className={"date-chip" + (late ? " late" : "")}>
                {late && <TriangleAlert size={12} aria-hidden />}
                {late ? "Overdue · " : r.done ? "Done · " : ""}
                {dubaiDate(text(r, "due"))}
              </span>
            </li>
          );
        })}
      </ul>
    );
  }

  const heading = (
    <div className="page-head">
      <div>
        <h1>CRM &amp; Sales</h1>
        <p>Leads, pipeline, clients and follow-ups shared by all four founders.</p>
      </div>
      {/* A profile has its own record-linked actions, so the generic ones would be ambiguous there. */}
      {!profileId && (
        <div className="head-actions">
          <button className="btn" onClick={() => show("Record meeting")}>
            Record meeting
          </button>
          <button className="btn primary" onClick={() => show("New lead")}>
            <Plus size={16} aria-hidden /> New lead
          </button>
        </div>
      )}
    </div>
  );
  const tabs = (
    <nav className="tabs" aria-label="CRM views">
      {views.map(([key, label]) => (
        <Link
          key={key}
          href={key === "overview" ? "/admin/crm" : "/admin/crm?view=" + key}
          aria-current={!profileId && view === key ? "page" : undefined}
        >
          {label}
        </Link>
      ))}
    </nav>
  );
  const notice = (
    <>
      {message && (
        <div className={"toast" + (message.error ? " error" : "")} role={message.error ? "alert" : "status"}>
          {message.text}
          <button className="icon-btn ghost" aria-label="Dismiss message" onClick={() => setMessage(undefined)}>
            <X size={14} />
          </button>
        </div>
      )}
      {error && <ErrorState message={error} retry={changed} />}
    </>
  );

  let body;
  if (!s) {
    body = (
      <div className="metric-grid">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="kpi" />
        ))}
      </div>
    );
  } else if (profileId) {
    body = !detail || detail.id !== profileId ? <Skeleton className="page-skeleton" /> : Profile();
  } else if (view === "overview") {
    body = <OverviewView s={s} days={days} setDays={setDays} />;
  } else {
    body = (
      <>
        <div className="toolbar">
          {["pipeline", "leads", "clients"].includes(view) && (
            <label className="find">
              <Search size={16} aria-hidden />
              <input
                type="search"
                placeholder={view === "clients" ? "Search clients, contacts, email or phone" : "Search name, company, email, phone or LD-ref"}
                aria-label="Search records"
                value={filters.q || ""}
                onChange={(e) => filter("q", e.target.value)}
              />
            </label>
          )}
          {(view === "pipeline" || view === "leads") && (
            <>
              {select("owner_id", "All founders", ownerOptions)}
              {view === "leads" && select("stage", "All stages", stages.map((x) => [x, x]))}
              {select("priority", "All priorities", priorities.map((x) => [x, x]))}
              {select("source", "All sources", s.sources.map((x) => [x.name, x.name || "Unspecified"]))}
              <details className="more-filters">
                <summary>
                  <Filter size={15} aria-hidden /> Dates &amp; archive
                </summary>
                <div>
                  <label>
                    Created from
                    <input type="date" value={filters.date_from || ""} onChange={(e) => filter("date_from", e.target.value)} />
                  </label>
                  <label>
                    Created to
                    <input type="date" value={filters.date_to || ""} onChange={(e) => filter("date_to", e.target.value)} />
                  </label>
                  <label className="check">
                    <input type="checkbox" checked={filters.archived === "true"} onChange={(e) => filter("archived", e.target.checked ? "true" : "")} />
                    Show archived leads
                  </label>
                </div>
              </details>
              {activeFilters > 0 && (
                <button className="btn ghost" onClick={() => setFilters({})}>
                  Clear filters
                </button>
              )}
              <span className="toolbar-end">
                {view === "pipeline" && (
                  <span className="seg" role="group" aria-label="Pipeline layout">
                    <button aria-pressed={mode === "board"} onClick={() => setMode("board")}>
                      <Columns3 size={15} aria-hidden /> Board
                    </button>
                    <button aria-pressed={mode === "list"} onClick={() => setMode("list")}>
                      <Table2 size={15} aria-hidden /> List
                    </button>
                  </span>
                )}
                <a className="btn" href={"/api/erp/v1/crm/leads.csv?" + query} download>
                  <Download size={15} aria-hidden /> CSV
                </a>
              </span>
            </>
          )}
          {view === "clients" && (
            <span className="toolbar-end">
              <a className="btn" href="/api/erp/v1/crm/clients.csv" download>
                <Download size={15} aria-hidden /> CSV
              </a>
              <button className="btn primary" onClick={() => show("New client")}>
                <Plus size={15} aria-hidden /> New client
              </button>
            </span>
          )}
          {view === "enquiries" && (
            <span className="toolbar-end">
              <button className="btn primary" onClick={() => show("New enquiry")}>
                <Plus size={15} aria-hidden /> New enquiry
              </button>
            </span>
          )}
          {view === "meetings" && (
            <span className="toolbar-end">
              <button className="btn primary" onClick={() => show("Record meeting")}>
                <Plus size={15} aria-hidden /> Record meeting
              </button>
            </span>
          )}
          {view === "followups" && (
            <>
              <span className="seg" role="group" aria-label="Follow-up state">
                {[
                  ["open", "Open"],
                  ["overdue", "Overdue"],
                  ["upcoming", "Next 7 days"],
                  ["done", "Completed"],
                  ["all", "All"],
                ].map(([k, l]) => (
                  <button
                    key={k}
                    aria-pressed={followState === k}
                    onClick={() => {
                      setFollowState(k);
                      setPage(1);
                    }}
                  >
                    {l}
                  </button>
                ))}
              </span>
              <span className="seg" role="group" aria-label="Follow-up owner">
                <button aria-pressed={filters.owner_id === String(user.id)} onClick={() => filter("owner_id", String(user.id))}>
                  Mine
                </button>
                <button aria-pressed={!filters.owner_id} onClick={() => filter("owner_id", "")}>
                  Company
                </button>
              </span>
              <span className="toolbar-end">
                <button className="btn primary" onClick={() => show("Schedule follow-up")}>
                  <Plus size={15} aria-hidden /> Schedule follow-up
                </button>
              </span>
            </>
          )}
          {view === "activity" && (
            <span className="toolbar-end">
              <a className="btn" href="/api/erp/v1/crm/activity.csv" download>
                <Download size={15} aria-hidden /> Export activity CSV
              </a>
            </span>
          )}
        </div>
        {!list ? (
          <Skeleton className="list tall" />
        ) : view === "pipeline" && mode === "board" ? (
          <>
            <p className="board-help muted">
              Drag a card to another stage, or use its <b>Move</b> button. Won opens conversion and Lost asks for a reason.
              {list.total > list.items.length && " Showing the 100 most recent matching leads; refine the filters to see others."}
            </p>
            <Board
              items={list.items}
              s={s}
              user={user}
              onChanged={changed}
              onDialog={(action, row, stage) => show(action, row, "lead", stage)}
              onMessage={(t, err) => setMessage({ text: t, error: err })}
            />
          </>
        ) : view === "pipeline" || view === "leads" ? (
          <section className="card flush">
            {!list.items.length ? (
              <Empty
                title={activeFilters ? "No leads match these filters" : "No leads yet"}
                text={activeFilters ? "Clear or change the filters." : "Create the first lead to start the pipeline."}
                action={!activeFilters && <button className="btn primary" onClick={() => show("New lead")}>New lead</button>}
              />
            ) : (
              <div className="table-scroll">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Lead</th>
                      <th>Stage</th>
                      <th className="hide-sm">Owner</th>
                      <th className="hide-sm">Priority</th>
                      <th className="num">Value · AED</th>
                      <th>Next follow-up</th>
                      <th className="hide-md">Source</th>
                      <th className="hide-md">Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.items.map((r) => {
                      const due = text(r, "next_followup");
                      return (
                        <tr key={r.id}>
                          <td>
                            <Link href={recordLink("lead", r.id)} className="rowlink">
                              <b>{text(r, "name")}</b>
                              <small>
                                {text(r, "ref")}
                                {text(r, "contact") && " · " + text(r, "contact")}
                              </small>
                            </Link>
                          </td>
                          <td>
                            <span className={"stage-pill st-" + text(r, "stage").toLowerCase()}>{text(r, "stage")}</span>
                          </td>
                          <td className="hide-sm">{founder(r.owner_id)}</td>
                          <td className="hide-sm">
                            <span className={"prio " + text(r, "priority").toLowerCase()}>{text(r, "priority")}</span>
                          </td>
                          <td className="num">{r.value === null ? "—" : amount(text(r, "value"))}</td>
                          <td className={due && due < today ? "late-text" : ""}>{due ? dubaiDate(due) : "—"}</td>
                          <td className="hide-md">{text(r, "source")}</td>
                          <td className="hide-md">{dubaiDate(text(r, "created_at")).replace(/,.*$/, "")}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <Pager page={page} total={list.total} size={25} set={setPage} />
          </section>
        ) : view === "clients" ? (
          <section className="card flush">
            {!list.items.length ? (
              <Empty title={filters.q ? "No clients match" : "No clients yet"} text="Clients are created directly or when a lead converts." />
            ) : (
              <div className="table-scroll">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Client</th>
                      <th>Type</th>
                      <th>Status</th>
                      <th className="hide-sm">Email</th>
                      <th className="hide-md">Phone</th>
                      <th className="hide-md">Country</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.items.map((r) => (
                      <tr key={r.id}>
                        <td>
                          <Link href={recordLink("client", r.id)} className="rowlink">
                            <b>{text(r, "name")}</b>
                          </Link>
                        </td>
                        <td>{text(r, "kind")}</td>
                        <td>
                          <span className={"status " + (text(r, "status") === "Active" ? "ok" : "warn")}>{text(r, "status")}</span>
                        </td>
                        <td className="hide-sm">{text(r, "email") || "—"}</td>
                        <td className="hide-md">{text(r, "phone") || "—"}</td>
                        <td className="hide-md">{text(r, "country") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager page={page} total={list.total} size={25} set={setPage} />
          </section>
        ) : view === "enquiries" ? (
          <section className="card flush">
            {!list.items.length ? (
              <Empty title="No enquiries yet" text="Record a new or existing-client enquiry." />
            ) : (
              <div className="table-scroll">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Requirement</th>
                      <th>Status</th>
                      <th className="hide-sm">Founder</th>
                      <th className="hide-sm">Source</th>
                      <th className="num">Budget · AED</th>
                      <th>Follow-up</th>
                      <th>Files</th>
                    </tr>
                  </thead>
                  <tbody>
                    {list.items.map((r) => (
                      <tr key={r.id}>
                        <td>
                          <button className="linkish" onClick={() => void revise("enquiries", r.id)}>
                            {text(r, "requirement")}
                          </button>
                          <small className="subline">
                            {r.lead_id ? (
                              <Link href={recordLink("lead", Number(r.lead_id))}>Lead LD-{String(r.lead_id).padStart(6, "0")}</Link>
                            ) : r.client_id ? (
                              <Link href={recordLink("client", Number(r.client_id))}>Existing client</Link>
                            ) : (
                              "New enquiry"
                            )}{" "}
                            · {dubaiDate(text(r, "created_at")).replace(/,.*$/, "")}
                          </small>
                        </td>
                        <td>
                          <span className={"status " + (text(r, "status") === "Closed" ? "warn" : "ok")}>{text(r, "status")}</span>
                        </td>
                        <td className="hide-sm">{founder(r.owner_id)}</td>
                        <td className="hide-sm">{text(r, "source")}</td>
                        <td className="num">{r.budget === null ? "—" : amount(text(r, "budget"))}</td>
                        <td>{text(r, "followup_date") ? dubaiDate(text(r, "followup_date")) : "—"}</td>
                        <td>
                          <button className="btn ghost small" onClick={() => show("Attach file", r, "enquiry")}>
                            <Paperclip size={14} aria-hidden /> Attach
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager page={page} total={list.total} size={25} set={setPage} />
          </section>
        ) : view === "meetings" ? (
          <section className="card flush">
            {!list.items.length ? (
              <Empty title="No meetings recorded" text="Record client meetings or internal meetings with action items." />
            ) : (
              <ul className="meeting-list">
                {list.items.map((r) => (
                  <li key={r.id}>
                    <span className="date-chip">{dubaiDate(text(r, "at"))}</span>
                    <span className="follow-main">
                      <b>{text(r, "summary")}</b>
                      <small>
                        {text(r, "participants") || "No participants listed"} · {founder(r.owner_id)}
                        {!r.lead_id && !r.client_id ? " · Internal meeting" : ""}
                      </small>
                      {text(r, "decisions") && <small>Decisions: {text(r, "decisions")}</small>}
                      {text(r, "actions") && (
                        <small>
                          Actions: {text(r, "actions")}
                          {text(r, "deadline") && " · due " + dubaiDate(text(r, "deadline"))}
                        </small>
                      )}
                    </span>
                    <span className="row-actions">
                      {r.lead_id ? (
                        <Link className="btn ghost small" href={recordLink("lead", Number(r.lead_id))}>Lead</Link>
                      ) : r.client_id ? (
                        <Link className="btn ghost small" href={recordLink("client", Number(r.client_id))}>Client</Link>
                      ) : null}
                      <button className="btn small" onClick={() => void revise("meetings", r.id)}>
                        Edit notes
                      </button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            <Pager page={page} total={list.total} size={25} set={setPage} />
          </section>
        ) : view === "followups" ? (
          <section className="card flush">
            {followList(list.items)}
            <Pager page={page} total={list.total} size={25} set={setPage} />
          </section>
        ) : (
          <section className="card">
            <Timeline items={list.items} />
            <Pager page={page} total={list.total} size={25} set={setPage} />
          </section>
        )}
      </>
    );
  }

  function Profile() {
    const d = detail!;
    const isLead = profileKind === "lead";
    const stage = text(d, "stage");
    const closed = ["Won", "Lost"].includes(stage);
    const timeline = children(d, "timeline").filter(
      (e) => tlKind === "all" || text(e, "kind").startsWith(tlKind),
    );
    const facts: [string, string, typeof Mail?][] = isLead
      ? [
          ["Contact", text(d, "contact")],
          ["Email", text(d, "email"), Mail],
          ["Phone", text(d, "phone"), Phone],
          ["Website", text(d, "website"), Globe],
          ["Location", [text(d, "location"), text(d, "country")].filter(Boolean).join(", "), MapPin],
          ["Source", text(d, "source")],
          ["Priority", text(d, "priority")],
          ["Expected close", text(d, "expected_close") && dubaiDate(text(d, "expected_close"))],
          ["Acquired by", founder(d.initial_owner_id)],
          ["Created", dubaiDate(text(d, "created_at"))],
          ["Last updated", dubaiDate(text(d, "updated_at"))],
          ["Lost reason", text(d, "lost_reason")],
        ]
      : [
          ["Type", text(d, "kind")],
          ["Status", text(d, "status")],
          ["Email", text(d, "email"), Mail],
          ["Phone", text(d, "phone"), Phone],
          ["Website", text(d, "website"), Globe],
          ["Country", text(d, "country"), MapPin],
          ["Address", text(d, "address")],
          ["Billing details", text(d, "billing")],
        ];
    const act = (a: Action, primary = false) => (
      <button key={a} className={"btn" + (primary ? " primary" : "") + (a === "Archive lead" ? " danger" : "")} onClick={() => show(a, d, profileKind)}>
        {a}
      </button>
    );
    return (
      <>
        <header className="profile-head card">
          <Link href={isLead ? "/admin/crm?view=pipeline" : "/admin/crm?view=clients"} className="textlink back">
            <ArrowLeft size={14} aria-hidden /> Back to {isLead ? "pipeline" : "clients"}
          </Link>
          <div className="profile-title">
            <span className="profile-avatar" aria-hidden>
              {initials(text(d, "name"))}
            </span>
            <div>
              <small>{isLead ? text(d, "ref") + " · Lead" : "Client profile · " + text(d, "kind")}</small>
              <h2>{text(d, "name")}</h2>
              <div className="profile-meta">
                {isLead ? (
                  <>
                    <span className={"stage-pill st-" + stage.toLowerCase()}>{stage}</span>
                    <span>Owner: {founder(d.owner_id)}</span>
                    <span>{d.value === null ? "No estimate" : "AED " + amount(text(d, "value")) + " estimated"}</span>
                    {d.archived ? <Badge kind="warn">Archived</Badge> : null}
                  </>
                ) : (
                  <>
                    <span className={"status " + (text(d, "status") === "Active" ? "ok" : "warn")}>{text(d, "status")}</span>
                    <span>{children(d, "leads").length} opportunities</span>
                    <span>{children(d, "contacts").length} contacts</span>
                  </>
                )}
              </div>
            </div>
          </div>
          {isLead && (
            <ol className="stepper" aria-label="Stage progress">
              {openStages.concat(stage === "Lost" ? ["Lost"] : ["Won"]).map((x) => {
                const idx = stages.indexOf(stage);
                const xi = stages.indexOf(x);
                return (
                  <li key={x} className={x === stage ? "now" : xi < idx && stage !== "Lost" ? "past" : ""} aria-current={x === stage ? "step" : undefined}>
                    {x}
                  </li>
                );
              })}
            </ol>
          )}
          <div className="profile-actions">
            {isLead
              ? !d.archived && (
                  <>
                    {!closed && act("Move stage", true)}
                    {!closed && act("Convert lead")}
                    {act("Edit lead")}
                    {!closed && !d.client_id && act("Link client")}
                  </>
                )
              : (
                  <>
                    {act("Edit client", true)}
                    {act("Add contact")}
                  </>
                )}
            {!d.archived &&
              (["New enquiry", "Record meeting", "Schedule follow-up", "Log communication", "Attach file"] as Action[]).map((a) => act(a))}
            {isLead && !d.archived && act("Archive lead")}
          </div>
        </header>
        <div className="profile-grid">
          <div className="profile-col">
            <Card title={isLead ? "Opportunity details" : "Company profile"}>
              <dl className="facts">
                {facts
                  .filter(([, v]) => v)
                  .map(([k, v, Icon]) => (
                    <div key={k}>
                      <dt>{k}</dt>
                      <dd>
                        {Icon && <Icon size={14} aria-hidden />}
                        {k === "Email" ? <a href={"mailto:" + v}>{v}</a> : k === "Website" ? <a href={v} target="_blank" rel="noreferrer noopener">{v}</a> : v}
                      </dd>
                    </div>
                  ))}
              </dl>
              {isLead && text(d, "requirement") && (
                <div className="prose">
                  <h3>Service requirement</h3>
                  <p>{text(d, "requirement")}</p>
                </div>
              )}
              {text(d, "notes") && (
                <div className="prose">
                  <h3>Notes</h3>
                  <p>{text(d, "notes")}</p>
                </div>
              )}
              {isLead && d.client_id ? (
                <Link href={recordLink("client", Number(d.client_id))} className="textlink">
                  View linked client profile
                </Link>
              ) : null}
            </Card>
            {!isLead && (
              <Card title="Contacts" action={<button className="btn small" onClick={() => show("Add contact", d, "client")}>Add contact</button>}>
                {!children(d, "contacts").length ? (
                  <p className="empty-inline">No contacts yet.</p>
                ) : (
                  <ul className="contact-list">
                    {children(d, "contacts").map((c) => (
                      <li key={c.id}>
                        <span className="mini-avatar" aria-hidden>{initials(text(c, "name"))}</span>
                        <span>
                          <b>
                            {text(c, "name")} {c.primary ? <Badge kind="live">Primary</Badge> : null}
                          </b>
                          <small>{[text(c, "title"), text(c, "email"), text(c, "phone")].filter(Boolean).join(" · ") || "No contact details"}</small>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            )}
            {!isLead && (
              <Card title="Leads & opportunities">
                {!children(d, "leads").length ? (
                  <p className="empty-inline">No linked opportunities.</p>
                ) : (
                  <ul className="contact-list">
                    {children(d, "leads").map((l) => (
                      <li key={l.id}>
                        <span className={"stage-pill st-" + text(l, "stage").toLowerCase()}>{text(l, "stage")}</span>
                        <span>
                          <Link href={recordLink("lead", l.id)}>
                            <b>{text(l, "name")}</b>
                          </Link>
                          <small>
                            {text(l, "ref")} · {l.value === null ? "No estimate" : "AED " + amount(text(l, "value"))}
                          </small>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            )}
            <Card title="Follow-ups">{followList(children(d, "followups"), true)}</Card>
            <Card title="Enquiries">
              {!children(d, "enquiries").length ? (
                <p className="empty-inline">No enquiries yet.</p>
              ) : (
                <ul className="contact-list">
                  {children(d, "enquiries").map((r) => (
                    <li key={r.id}>
                      <span className={"status " + (text(r, "status") === "Closed" ? "warn" : "ok")}>{text(r, "status")}</span>
                      <span>
                        <button className="linkish" onClick={() => void revise("enquiries", r.id)}>
                          {text(r, "requirement")}
                        </button>
                        <small>
                          {text(r, "source")}
                          {r.budget !== null && " · budget AED " + amount(text(r, "budget"))}
                          {text(r, "notes") && " · " + text(r, "notes")}
                        </small>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title="Meetings">
              {!children(d, "meetings").length ? (
                <p className="empty-inline">No meetings recorded.</p>
              ) : (
                <ul className="meeting-list plain">
                  {children(d, "meetings").map((r) => (
                    <li key={r.id}>
                      <span className="follow-main">
                        <button className="linkish" onClick={() => void revise("meetings", r.id)}>
                          {text(r, "summary")}
                        </button>
                        <small>
                          {dubaiDate(text(r, "at"))} · {text(r, "participants") || "No participants listed"}
                        </small>
                        {text(r, "decisions") && <small>Decisions: {text(r, "decisions")}</small>}
                        {text(r, "actions") && <small>Actions: {text(r, "actions")}</small>}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title="Documents">
              {!children(d, "files").length ? (
                <p className="empty-inline">No attachments yet. TXT, PDF, PNG or JPEG up to 1 MiB.</p>
              ) : (
                <ul className="contact-list">
                  {children(d, "files").map((f) => (
                    <li key={f.id}>
                      <Paperclip size={16} aria-hidden />
                      <a href={"/api/erp/v1/crm/files/" + f.id} download>
                        {text(f, "name")}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
          <Card title="Activity timeline" sub="Unified, append-only history of this record" className="timeline-card">
            <div className="chips" role="group" aria-label="Filter timeline">
              {timelineKinds.map(([k, l]) => (
                <button key={k} aria-pressed={tlKind === k} onClick={() => setTlKind(k)}>
                  {l}
                </button>
              ))}
            </div>
            <Timeline items={timeline} />
            <p className="card-note">Quotations, projects, invoices and payments will join this timeline in later phases.</p>
          </Card>
        </div>
      </>
    );
  }

  return (
    <div className="page crm">
      {heading}
      {tabs}
      {notice}
      {body}
      {editor && s && (
        <Editor
          {...editor}
          parentKind={editor.kind}
          user={user}
          stats={s}
          onClose={() => setEditor(undefined)}
          onSaved={saved}
        />
      )}
      <span className="sr-only" aria-live="polite">
        {list ? list.total + " records" : ""}
      </span>
    </div>
  );
}
