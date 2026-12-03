import { lazy, Suspense, useEffect, useState } from "react";
import {
  CalendarDays,
  ChartSpline,
  Table2,
  TrendingUp,
  Target,
  Trophy,
  CalendarClock,
  ArrowRight,
  ArrowUpRight,
  FolderKanban,
  ShieldCheck,
  TriangleAlert,
  CircleCheck,
  Circle,
} from "lucide-react";
import { amount, api, type Overview } from "../data";
import {
  dubaiDate,
  dubaiToday,
  eventLabel,
  openStages,
  recordLink,
  relative,
  request,
  text,
  type Row,
} from "../crm/model";
import { createActions, useShell } from "../shell/Shell";
import { Link } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";

const FinanceChart = lazy(() =>
  import("./Charts").then((m) => ({ default: m.FinanceChart })),
);
const Donut = lazy(() => import("./Charts").then((m) => ({ default: m.Donut })));
const colors = ["var(--forest-700)", "var(--brass)", "var(--sage)", "#5f8f78", "var(--sand)", "#7a5420"];
const periods = [
  [7, "Last 7 days"],
  [30, "Last 30 days"],
  [90, "Last 90 days"],
  [365, "Last 12 months"],
] as const;

function greeting() {
  const hour = Number(
    new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Dubai",
      hour: "numeric",
      hour12: false,
    }).format(new Date()),
  );
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}

export function Dashboard() {
  const { user, refreshCrm } = useShell();
  const [days, setDays] = useState(
    Number(localStorage.getItem("masara-period")) || 30,
  );
  const [d, setData] = useState<Overview>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [table, setTable] = useState(false);
  const [busy, setBusy] = useState<number>();
  useEffect(() => {
    let live = true;
    setError("");
    api<Overview>("dashboard?days=" + days)
      .then((r) => live && setData(r))
      .catch((e) => live && setError((e as Error).message));
    return () => {
      live = false;
    };
  }, [days, retry]);
  async function complete(r: Row) {
    setBusy(r.id);
    try {
      await request("followups/" + r.id, user, "PATCH", { done: true });
      setRetry((n) => n + 1);
      refreshCrm();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(undefined);
    }
  }
  const s = d?.crm;
  const label = periods.find((p) => p[0] === days)?.[1] || "Last 30 days";
  const first = user.name.split(" ")[0];
  const maxStage = Math.max(1, ...(s?.pipeline.map((p) => p.count) || [1]));
  const sourceTotal = s?.sources.reduce((a, b) => a + b.count, 0) || 0;
  const today = dubaiToday();
  return (
    <div className="page dash">
      <div className="page-head">
        <div>
          <h1>Business overview</h1>
          <p>
            {greeting()}, {first}. Here&apos;s what&apos;s happening across
            MASARA OS.
          </p>
        </div>
        <label className="period-select">
          <CalendarDays size={16} aria-hidden />
          <span className="sr-only">Reporting period</span>
          <select
            value={days}
            onChange={(e) => {
              setDays(Number(e.target.value));
              localStorage.setItem("masara-period", e.target.value);
            }}
          >
            {periods.map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && (
        <ErrorState message={error} retry={() => setRetry((n) => n + 1)} />
      )}
      <div className="dash-grid">
        <div className="dash-main">
          <section className="kpis" aria-label="Sales indicators">
            {!s ? (
              [0, 1, 2, 3].map((i) => <Skeleton key={i} className="kpi" />)
            ) : (
              <>
                <Link href="/admin/crm?view=pipeline" className="kpi highlight">
                  <span className="kpi-label">
                    <TrendingUp size={17} aria-hidden /> Open pipeline
                  </span>
                  <strong>
                    <small>AED</small> {amount(s.pipeline_value)}
                  </strong>
                  <span className="kpi-sub">
                    {s.active} open opportunities · estimate, not revenue
                  </span>
                </Link>
                <Link href="/admin/crm?view=leads" className="kpi">
                  <span className="kpi-label">
                    <Target size={17} aria-hidden /> New leads
                  </span>
                  <strong>{s.new}</strong>
                  <span className="kpi-sub">
                    {label.toLowerCase()} ·{" "}
                    {s.conversion === null
                      ? "no leads yet"
                      : s.conversion + "% converted"}
                  </span>
                </Link>
                <Link href="/admin/crm?view=leads&stage=Won" className="kpi">
                  <span className="kpi-label">
                    <Trophy size={17} aria-hidden /> Won opportunities
                  </span>
                  <strong>{s.won_period}</strong>
                  <span className="kpi-sub">
                    AED {amount(s.won_value_period)} estimated ·{" "}
                    {s.lost_period} lost
                  </span>
                </Link>
                <Link
                  href="/admin/crm?view=followups&mine=1"
                  className={"kpi" + (s.my_overdue ? " alert" : "")}
                >
                  <span className="kpi-label">
                    <CalendarClock size={17} aria-hidden /> My follow-ups
                  </span>
                  <strong>{s.my_upcoming}</strong>
                  <span className="kpi-sub">
                    due within 7 days ·{" "}
                    <b className={s.my_overdue ? "late-text" : ""}>
                      {s.my_overdue} overdue
                    </b>
                  </span>
                </Link>
              </>
            )}
          </section>
          <div className="dash-row">
            <Card
              title="Financial performance"
              sub={"Revenue vs expenses · posted journals · AED · " + (d?.period || "")}
              badge={<Badge kind="live">Live</Badge>}
              action={
                <button
                  className="icon-btn"
                  aria-label={table ? "Show chart" : "Show data table"}
                  onClick={() => setTable(!table)}
                >
                  {table ? <ChartSpline size={18} /> : <Table2 size={18} />}
                </button>
              }
            >
              {!d ? (
                <Skeleton className="chart" />
              ) : (
                <>
                  <dl className="mini-stats">
                    {[
                      ["Revenue · month", d.revenue],
                      ["Expenses · month", d.expenses],
                      ["Net profit · month", d.profit],
                      ["Receivables", d.outstanding],
                    ].map(([k, v]) => (
                      <div key={k}>
                        <dt>{k}</dt>
                        <dd>AED {amount(v)}</dd>
                      </div>
                    ))}
                  </dl>
                  {table ? (
                    <table className="data">
                      <caption className="sr-only">
                        Posted revenue and expenses by month, AED
                      </caption>
                      <thead>
                        <tr>
                          <th>Month</th>
                          <th>Revenue · AED</th>
                          <th>Expenses · AED</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.trend.map((t) => (
                          <tr key={t.month}>
                            <td>{t.month}</td>
                            <td>{amount(t.revenue)}</td>
                            <td>{amount(t.expenses)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <div
                      className="chart"
                      role="img"
                      aria-label={
                        "Posted revenue and expenses by month, " +
                        (d.trend[0]?.month || "") +
                        " to " +
                        (d.trend[d.trend.length - 1]?.month || "") +
                        ", AED"
                      }
                    >
                      <Suspense fallback={<Skeleton className="chart" />}>
                        <FinanceChart data={d.trend} />
                      </Suspense>
                    </div>
                  )}
                  <p className="card-note">
                    {d.finance && !d.finance.has_postings
                      ? "No transactions are posted yet, so every figure is zero. "
                      : ""}
                    From the general ledger: recognized revenue and posted
                    expenses for the current month, Asia/Dubai.{" "}
                    <Link href="/admin/accounts" className="textlink">
                      Finance <ArrowRight size={14} />
                    </Link>
                  </p>
                </>
              )}
            </Card>
            <Card
              title="Sales pipeline"
              sub="Open opportunities by stage · current"
              badge={<Badge kind="live">Live</Badge>}
              action={
                <Link href="/admin/crm?view=pipeline" className="textlink">
                  Board <ArrowRight size={14} />
                </Link>
              }
            >
              {!s ? (
                <Skeleton className="list" />
              ) : !s.active ? (
                <Empty
                  title="No open opportunities"
                  text="Leads you create appear here by sales stage."
                  action={<Link href="/admin/crm?create=lead">Create a lead</Link>}
                />
              ) : (
                <>
                  <p className="big-figure">
                    <small>AED</small> {amount(s.pipeline_value)}
                    <span> · {s.active} open</span>
                  </p>
                  <ul className="stage-bars">
                    {s.pipeline
                      .filter((p) => openStages.includes(p.stage))
                      .map((p) => (
                        <li key={p.stage}>
                          <span className="stage-name">{p.stage}</span>
                          <span className="bar" aria-hidden>
                            <i style={{ width: (100 * p.count) / maxStage + "%" }} />
                          </span>
                          <b>{p.count}</b>
                          <small>AED {amount(p.value)}</small>
                        </li>
                      ))}
                  </ul>
                  {s.missing_estimates > 0 && (
                    <p className="card-note">
                      {s.missing_estimates} open lead
                      {s.missing_estimates > 1 ? "s have" : " has"} no estimate.
                    </p>
                  )}
                </>
              )}
            </Card>
          </div>
          <div className="dash-row">
            <Card
              title="My active leads"
              sub={"Assigned to " + first}
              badge={<Badge kind="live">Live</Badge>}
              action={
                <Link
                  href={"/admin/crm?view=leads&owner_id=" + user.id}
                  className="textlink"
                >
                  View all <ArrowRight size={14} />
                </Link>
              }
            >
              {!s ? (
                <Skeleton className="list" />
              ) : !s.my_leads.length ? (
                <Empty
                  title="No open leads assigned to you"
                  text="Create a lead or ask a founder to reassign one."
                  action={<Link href="/admin/crm?create=lead">Create a lead</Link>}
                />
              ) : (
                <div className="table-scroll">
                  <table className="data compact">
                    <thead>
                      <tr>
                        <th>Lead</th>
                        <th>Stage</th>
                        <th className="num">Value · AED</th>
                        <th>Next follow-up</th>
                      </tr>
                    </thead>
                    <tbody>
                      {s.my_leads.map((l) => {
                        const due = text(l, "next_followup");
                        return (
                          <tr key={l.id}>
                            <td>
                              <Link href={recordLink("lead", l.id)} className="rowlink">
                                <b>{text(l, "name")}</b>
                                <small>{text(l, "ref")}</small>
                              </Link>
                            </td>
                            <td>
                              <span className={"stage-pill st-" + text(l, "stage").toLowerCase()}>
                                {text(l, "stage")}
                              </span>
                            </td>
                            <td className="num">
                              {l.value === null ? "—" : amount(text(l, "value"))}
                            </td>
                            <td className={due && due < today ? "late-text" : ""}>
                              {due ? (due < today ? "Overdue · " : "") + dubaiDate(due) : "—"}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card
              title="Leads by source"
              sub="All unarchived leads · each lead has one source"
              badge={<Badge kind="live">Live</Badge>}
            >
              {!s ? (
                <Skeleton className="list" />
              ) : !sourceTotal ? (
                <Empty title="No leads yet" text="Sources appear once leads are recorded." />
              ) : (
                <div className="donut-wrap">
                  <div className="donut" role="img" aria-label="Lead source breakdown">
                    <Suspense fallback={<Skeleton className="donut" />}>
                      <Donut data={s.sources.slice(0, 6)} />
                    </Suspense>
                    <span className="donut-center">
                      <b>{sourceTotal}</b>
                      <small>leads</small>
                    </span>
                  </div>
                  <ul className="legend-list">
                    {s.sources.slice(0, 6).map((r, i) => (
                      <li key={r.name}>
                        <i style={{ background: colors[i % colors.length] }} aria-hidden />
                        {r.name || "Unspecified"}
                        <b>{Math.round((100 * r.count) / sourceTotal)}%</b>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>
          </div>
          <div className="dash-row">
            <Card
              title="Active projects"
              sub={
                d?.delivery
                  ? d.delivery.active_projects +
                    " active · " +
                    d.delivery.open_tasks +
                    " open tasks · " +
                    d.delivery.overdue_tasks +
                    " overdue"
                  : ""
              }
              badge={<Badge kind="live">Live</Badge>}
              action={
                <Link href="/admin/projects" className="textlink">
                  Projects <ArrowRight size={14} />
                </Link>
              }
            >
              {!d ? (
                <Skeleton className="list" />
              ) : !d.delivery || !d.delivery.projects.length ? (
                <Empty
                  title="No active projects"
                  text="Projects created from CRM clients appear here with live task progress."
                />
              ) : (
                <div className="table-scroll">
                  <table className="data compact">
                    <thead>
                      <tr>
                        <th>Project</th>
                        <th className="hide-sm">Client</th>
                        <th>Progress</th>
                        <th>Health</th>
                      </tr>
                    </thead>
                    <tbody>
                      {d.delivery.projects.slice(0, 6).map((p) => (
                        <tr key={p.id}>
                          <td>
                            <Link href={"/admin/projects?project=" + p.id} className="with-icon">
                              <FolderKanban size={16} aria-hidden /> <b>{p.name}</b>
                            </Link>
                          </td>
                          <td className="hide-sm">{p.client_name}</td>
                          <td>
                            <span className="progress" aria-label={p.progress + "% complete"}>
                              <i style={{ width: p.progress + "%" }} />
                            </span>
                            <small>{p.progress}%</small>
                          </td>
                          <td>
                            <span
                              className={
                                "status " +
                                (p.health === "On track" || p.health === "Completed"
                                  ? "ok"
                                  : p.health === "Overdue"
                                    ? "bad"
                                    : "warn")
                              }
                            >
                              {p.health}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
            <Card
              title="My follow-ups"
              sub={"Personal tasks · " + label.toLowerCase() + " and next 7 days"}
              badge={<Badge kind="live">Live</Badge>}
              action={
                <Link href="/admin/crm?view=followups&mine=1" className="textlink">
                  View all <ArrowRight size={14} />
                </Link>
              }
            >
              {!s ? (
                <Skeleton className="list" />
              ) : (
                <>
                  <div className="task-progress">
                    <span
                      className="check-ring"
                      style={{
                        ["--p" as string]:
                          (s.my_tasks.total ? (100 * s.my_tasks.done) / s.my_tasks.total : 0) + "%",
                      }}
                      aria-hidden
                    />
                    <b>
                      {s.my_tasks.done} / {s.my_tasks.total} completed
                    </b>
                    <small>
                      {s.my_tasks.total
                        ? Math.round((100 * s.my_tasks.done) / s.my_tasks.total) + "%"
                        : "—"}
                    </small>
                  </div>
                  {!s.reminders.length ? (
                    <p className="empty-inline">Nothing due this week. Nice work.</p>
                  ) : (
                    <ul className="checklist">
                      {s.reminders.slice(0, 4).map((r) => {
                        const late = text(r, "due") < today;
                        return (
                          <li key={r.id}>
                            <button
                              aria-label={"Mark complete: " + text(r, "subject")}
                              disabled={busy === r.id}
                              onClick={() => void complete(r)}
                            >
                              {busy === r.id ? <CircleCheck size={18} /> : <Circle size={18} />}
                            </button>
                            <span>
                              {text(r, "subject")}
                              <small>
                                {text(r, "lead_name") || text(r, "client_name") || "Internal"} ·{" "}
                                <span className={late ? "late-text" : ""}>
                                  {late ? "Overdue " : "Due "}
                                  {dubaiDate(text(r, "due"))}
                                </span>
                              </small>
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </>
              )}
            </Card>
          </div>
        </div>
        <aside className="dash-side" aria-label="Contextual panels">
          <Card title="Quick actions">
            <div className="quick-grid">
              {createActions
                .filter(
                  (a) =>
                    a.label !== "New enquiry" &&
                    a.label !== "New task" &&
                    (!a.seat || user.canWriteFinance),
                )
                .map((a) =>
                  a.href ? (
                    <Link key={a.label} href={a.href} className="quick">
                      <a.icon size={20} aria-hidden />
                      {a.label}
                    </Link>
                  ) : (
                    <span
                      key={a.label}
                      className="quick disabled"
                      aria-disabled="true"
                      title={"Planned · " + a.planned}
                    >
                      <a.icon size={20} aria-hidden />
                      {a.label}
                      <em>Planned</em>
                    </span>
                  ),
                )}
            </div>
          </Card>
          {d?.billing && (
            <Card
              title="Quotations and invoices"
              sub="Company-wide · from issued documents and the ledger"
              badge={<Badge kind="live">Live</Badge>}
              action={
                <Link href="/admin/invoices" className="textlink">
                  Invoices <ArrowRight size={14} />
                </Link>
              }
            >
              <dl className="stat-list" aria-label="Billing figures">
                <div><dt>Invoiced this month</dt><dd>AED {amount(d.billing.invoiced_month)}</dd></div>
                <div><dt>Cash received this month</dt><dd>AED {amount(d.billing.received_month)}</dd></div>
                <div><dt>Outstanding ({d.billing.open_invoices})</dt><dd>AED {amount(d.billing.outstanding)}</dd></div>
                <div><dt>Overdue ({d.billing.overdue_count})</dt><dd className={d.billing.overdue_count ? "late-text" : ""}>AED {amount(d.billing.overdue)}</dd></div>
                <div><dt>Open quotations ({d.billing.quotes_open})</dt><dd>AED {amount(d.billing.quotes_open_value)}</dd></div>
              </dl>
              {d.billing.top_overdue.length > 0 && (
                <ul className="agenda" aria-label="Most overdue invoices">
                  {d.billing.top_overdue.map((r) => (
                    <li key={r.id}>
                      <span className="date-chip late">{r.days} d</span>
                      <span>
                        <Link href={"/admin/invoices?doc=" + r.id}><b>{r.number}</b></Link>
                        <small>{r.client} · AED {amount(r.balance)}</small>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {d.billing.accepted_unbilled_count > 0 && (
                <p className="card-note">
                  {d.billing.accepted_unbilled_count} accepted quotation(s) not fully invoiced.{" "}
                  <Link href="/admin/quotations?status=accepted" className="textlink">Review</Link>
                </p>
              )}
              {d.billing.my_drafts.length > 0 && (
                <p className="card-note">
                  Your drafts:{" "}
                  {d.billing.my_drafts.map((m, i) => (
                    <span key={String(m.id)}>
                      {i ? ", " : ""}
                      <Link href={`/admin/${m.kind === "quotation" ? "quotations" : "invoices"}?doc=${m.id}`}>{String(m.title || m.kind + " #" + m.id)}</Link>
                    </span>
                  ))}
                </p>
              )}
            </Card>
          )}
          <Card
            title="Pending approvals"
            sub="Expense requests awaiting the finance founder"
            badge={<Badge kind="live">Live</Badge>}
            action={
              <Link href="/admin/accounts?view=requests" className="textlink">
                Requests <ArrowRight size={14} />
              </Link>
            }
          >
            {!d ? (
              <Skeleton className="list" />
            ) : (
              <div className="approval-empty">
                <ShieldCheck size={22} aria-hidden />
                <p>
                  {d.finance && d.finance.pending_requests + d.finance.approved_unrecorded > 0 ? (
                    <>
                      <b>{d.finance.pending_requests}</b> awaiting a decision ·{" "}
                      <b>{d.finance.approved_unrecorded}</b> approved to record.{" "}
                      {user.canWriteFinance ? (
                        <Link href="/admin/accounts?view=requests&status=submitted">Review now</Link>
                      ) : (
                        "Only the finance founder can approve them."
                      )}
                    </>
                  ) : (
                    <>
                      Nothing is waiting for finance.
                      {user.canWriteFinance
                        ? " You hold the finance designation."
                        : " Your finance access is read-only; you can submit expense requests."}
                    </>
                  )}
                </p>
              </div>
            )}
          </Card>
          <Card
            title="Renewals due"
            sub="Next 30 days · estimates, not posted"
            badge={<Badge kind="live">Live</Badge>}
            action={
              <Link href="/admin/subscriptions" className="textlink">
                Subscriptions <ArrowRight size={14} />
              </Link>
            }
          >
            {!d ? (
              <Skeleton className="list" />
            ) : !d.finance?.renewals.length ? (
              <p className="empty-inline">No renewals in the next 30 days.</p>
            ) : (
              <ul className="agenda">
                {d.finance.renewals.slice(0, 5).map((r) => (
                  <li key={r.id}>
                    <span className={"date-chip" + (r.days_left <= 7 ? " late" : "")}>
                      {r.days_left < 0 ? "Expired" : r.days_left + " d"}
                    </span>
                    <span>
                      <b>{r.name}</b>
                      <small>
                        {dubaiDate(r.renewal_date)} · est. AED {amount(r.amount)}
                      </small>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card
            title="Upcoming follow-ups"
            sub="Company-wide · overdue and next 7 days"
            badge={<Badge kind="live">Live</Badge>}
          >
            {!s ? (
              <Skeleton className="list" />
            ) : !s.due_company.length ? (
              <p className="empty-inline">No follow-ups due this week.</p>
            ) : (
              <ul className="agenda">
                {s.due_company.slice(0, 5).map((r) => {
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
                          {text(r, "lead_name") || text(r, "client_name") || "Internal"} ·{" "}
                          {text(r, "owner")}
                        </small>
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
          <Card
            title="Recent activity"
            badge={<Badge kind="live">Live</Badge>}
            action={
              <Link href="/admin/crm?view=activity" className="textlink">
                View all <ArrowRight size={14} />
              </Link>
            }
          >
            {!s ? (
              <Skeleton className="list" />
            ) : !s.activity.length ? (
              <p className="empty-inline">No CRM activity recorded yet.</p>
            ) : (
              <ol className="feed">
                {s.activity.slice(0, 6).map((a) => (
                  <li key={a.id}>
                    <i aria-hidden />
                    <span>
                      <b>{eventLabel(text(a, "kind"))}</b>
                      <small>
                        {text(a, "lead_name") || text(a, "client_name") || text(a, "summary")}{" "}
                        · {text(a, "actor_name")} · {relative(text(a, "at"))}
                      </small>
                    </span>
                    {(a.lead_id || a.client_id) ? (
                      <Link
                        href={
                          a.lead_id
                            ? recordLink("lead", Number(a.lead_id))
                            : recordLink("client", Number(a.client_id))
                        }
                        aria-label={"Open record for " + eventLabel(text(a, "kind"))}
                        className="icon-btn ghost"
                      >
                        <ArrowUpRight size={15} />
                      </Link>
                    ) : null}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </aside>
      </div>
    </div>
  );
}
