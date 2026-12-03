import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowDownLeft,
  ArrowLeftRight,
  ArrowUpRight,
  BookOpen,
  CalendarClock,
  ChartSpline,
  Check,
  ChevronDown,
  Download,
  FileCheck2,
  HandCoins,
  Landmark,
  Lock,
  Paperclip,
  Plus,
  Receipt,
  Scale,
  Search,
  Table2,
  Undo2,
  Wallet,
  X,
} from "lucide-react";
import { Menu } from "../shell/Menu";
import { useShell } from "../shell/Shell";
import { Link, navigate, useLocation } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, type Row } from "../crm/model";
import { Modal } from "../projects/Forms";
import type { User } from "../data";
import {
  aed,
  cleanAmount,
  validAmount,
  eventLink,
  fin,
  financeLink,
  kindLabel,
  requestLink,
  statusClass,
  statusLabel,
  type Account,
  type Category,
  type ExpenseRequest,
  type FinanceEvent,
  type FinanceOverview,
  type OpenItem,
} from "./api";
import {
  AccountForm,
  CategoryForm,
  Field,
  RecordRequestForm,
  RequestForm,
  ReverseForm,
  StatementForm,
  TransactionForm,
  type TxKind,
} from "./Forms";
import "./finance.css";

const FinanceChart = lazy(() => import("../dashboard/Charts").then((m) => ({ default: m.FinanceChart })));

const views = [
  ["overview", "Overview"],
  ["transactions", "Transactions"],
  ["requests", "Expense requests"],
  ["items", "Receivables & payables"],
  ["banking", "Cash & bank"],
  ["reports", "Reports"],
  ["setup", "Chart & periods"],
] as const;

const txMenu: [TxKind, string][] = [
  ["income", "Income"],
  ["expense", "Expense"],
  ["receipt", "Customer receipt"],
  ["payment", "Supplier payment"],
  ["transfer", "Transfer"],
  ["advance", "Recognize advance"],
  ["journal", "Manual journal"],
  ["opening", "Opening balances"],
];

function Money({ value, strong }: { value: string | number; strong?: boolean }) {
  const n = Number(value);
  const text = (n < 0 ? "(" : "") + aed(Math.abs(n)) + (n < 0 ? ")" : "");
  return strong ? <b className="money">{text}</b> : <span className="money">{text}</span>;
}

function Toast({ message, clear }: { message?: { text: string; error?: boolean }; clear: () => void }) {
  if (!message) return null;
  return (
    <div className={"toast" + (message.error ? " error" : "")} role={message.error ? "alert" : "status"}>
      {message.text}
      <button className="icon-btn ghost" aria-label="Dismiss message" onClick={clear}>
        <X size={14} />
      </button>
    </div>
  );
}

function RecordMenu({ onPick }: { onPick: (k: TxKind) => void }) {
  return (
    <Menu
      label="Record transaction"
      className="record-menu"
      trigger={
        <span className="btn primary">
          <Plus size={16} aria-hidden /> Record <ChevronDown size={14} aria-hidden />
        </span>
      }
    >
      {(done) =>
        txMenu.map(([k, label]) => (
          <button
            key={k}
            role="menuitem"
            type="button"
            onClick={() => {
              done();
              onPick(k);
            }}
          >
            {label}
          </button>
        ))
      }
    </Menu>
  );
}

export function FinanceWorkspace() {
  const { user, refreshCrm } = useShell();
  const path = useLocation();
  const params = useMemo(() => new URLSearchParams(path.split("?")[1] || ""), [path]);
  const view = params.get("view") || "overview";
  const [tick, setTick] = useState(0);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [tx, setTx] = useState<{ kind: TxKind; preset?: Record<string, string> }>();
  const [newRequest, setNewRequest] = useState(false);
  const [event, setEvent] = useState<number>();
  const [req, setReq] = useState<number>();
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const keep = useRef(false);
  const seat = user.canWriteFinance;
  const changed = useCallback(() => {
    setTick((n) => n + 1);
    refreshCrm();
  }, [refreshCrm]);
  const say = useCallback((text: string, error?: boolean) => {
    keep.current = true;
    setMessage({ text, error });
  }, []);

  useEffect(() => {
    fin<Account[]>("/accounts", user).then(setAccounts).catch(() => setAccounts([]));
    fin<Category[]>("/categories", user).then(setCategories).catch(() => setCategories([]));
  }, [user, tick]);
  // Deep links: ?event=ID, ?request=ID, ?create=request|<kind>
  useEffect(() => {
    const e = Number(params.get("event")) || 0;
    const r = Number(params.get("request")) || 0;
    const c = params.get("create");
    if (!e && !r && !c) return;
    if (e) setEvent(e);
    if (r) setReq(r);
    if (c === "request") setNewRequest(true);
    else if (c && seat && txMenu.some(([k]) => k === c)) setTx({ kind: c as TxKind });
    const next = new URLSearchParams(params);
    ["event", "request", "create"].forEach((k) => next.delete(k));
    navigate("/admin/accounts" + (next.toString() ? "?" + next : ""), true);
  }, [params, seat]);
  useEffect(() => {
    if (keep.current) keep.current = false;
    else setMessage(undefined);
  }, [view]);

  const props = { user, tick, changed, say, accounts, categories, openEvent: setEvent, openRequest: setReq, record: (kind: TxKind, preset?: Record<string, string>) => setTx({ kind, preset }) };
  return (
    <div className="page finance">
      <div className="page-head">
        <div>
          <h1>Finance</h1>
          <p>
            AED double-entry books from posted journals.{" "}
            {seat ? "You hold the finance designation: you post, approve and reverse." : "Your access is read-only. You can submit expense requests."}
          </p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => setNewRequest(true)}>
            <Receipt size={16} aria-hidden /> Expense request
          </button>
          {seat && <RecordMenu onPick={(k) => setTx({ kind: k })} />}
        </div>
      </div>
      <nav className="tabs" aria-label="Finance views">
        {views.map(([key, label]) => (
          <Link key={key} href={key === "overview" ? "/admin/accounts" : financeLink(key)} aria-current={view === key ? "page" : undefined}>
            {label}
          </Link>
        ))}
      </nav>
      <Toast message={message} clear={() => setMessage(undefined)} />
      {view === "transactions" ? (
        <Transactions {...props} />
      ) : view === "requests" ? (
        <Requests {...props} create={() => setNewRequest(true)} />
      ) : view === "items" ? (
        <OpenItems {...props} />
      ) : view === "banking" ? (
        <Banking {...props} statement={Number(params.get("statement")) || 0} />
      ) : view === "reports" ? (
        <Reports {...props} kind={params.get("report") || "profit-and-loss"} />
      ) : view === "setup" ? (
        <Setup {...props} />
      ) : (
        <Overview {...props} />
      )}
      {tx && (
        <TransactionForm
          kind={tx.kind}
          preset={tx.preset}
          user={user}
          accounts={accounts}
          categories={categories}
          onClose={() => setTx(undefined)}
          onSaved={(r) => {
            setTx(undefined);
            say(`${txMenu.find(([k]) => k === tx.kind)?.[1] || "Transaction"} posted as ${r.number}.`);
            changed();
          }}
        />
      )}
      {newRequest && (
        <RequestForm
          user={user}
          categories={categories}
          onClose={() => setNewRequest(false)}
          onSaved={(id) => {
            setNewRequest(false);
            say("Expense request saved.");
            changed();
            navigate(requestLink(id));
          }}
        />
      )}
      {event && <EventDetail id={event} {...props} onClose={() => setEvent(undefined)} />}
      {req && <RequestDetail id={req} {...props} onClose={() => setReq(undefined)} />}
    </div>
  );
}

type ViewProps = {
  user: User;
  tick: number;
  changed: () => void;
  say: (t: string, error?: boolean) => void;
  accounts: Account[];
  categories: Category[];
  openEvent: (id: number) => void;
  openRequest: (id: number) => void;
  record: (kind: TxKind, preset?: Record<string, string>) => void;
};

/** Loads a finance endpoint. Data from a different path is never returned, so a view
 * cannot render another view's shape while the new one loads; a refresh of the same
 * path keeps the old figures on screen until the new ones arrive. */
function useData<T>(path: string, user: User, tick: number) {
  const [state, setState] = useState<{ path: string; data: T }>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let live = true;
    setError("");
    fin<T>(path, user)
      .then((d) => live && setState({ path, data: d }))
      .catch((e) => live && setError((e as Error).message));
    return () => {
      live = false;
    };
  }, [path, user, tick, retry]);
  return { data: state?.path === path ? state.data : undefined, error, retry: () => setRetry((n) => n + 1) };
}

// ---------- overview ----------

function Overview({ user, tick, openEvent, openRequest, record }: ViewProps) {
  const { data: d, error, retry } = useData<FinanceOverview>("/overview", user, tick);
  const [table, setTable] = useState(false);
  if (error) return <ErrorState message={error} retry={retry} />;
  const kpis: [string, string, string, typeof Wallet, string, boolean?][] = d
    ? [
        ["Cash and bank", d.cash, "Posted balance today", Wallet, financeLink("banking")],
        ["Revenue · " + d.period, d.revenue, "Recognized income this month", ArrowDownLeft, financeLink("reports", "report=profit-and-loss")],
        ["Expenses · " + d.period, d.expenses, "Posted costs this month", ArrowUpRight, financeLink("reports", "report=expense-breakdown")],
        ["Net profit · " + d.period, d.profit, "Revenue less expenses", Scale, financeLink("reports", "report=profit-and-loss")],
        ["Receivables", d.receivables, `AED ${aed(d.receivables_overdue)} overdue`, HandCoins, financeLink("items"), Number(d.receivables_overdue) > 0],
        ["Payables", d.payables, `AED ${aed(d.payables_overdue)} overdue`, Receipt, financeLink("items", "side=payable"), Number(d.payables_overdue) > 0],
      ]
    : [];
  return (
    <>
      {!d ? (
        <div className="metric-grid six">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <Skeleton key={i} className="kpi" />
          ))}
        </div>
      ) : (
        <section className="metric-grid six" aria-label="Financial position">
          {kpis.map(([label, value, note, Icon, href, alert]) => (
            <Link key={label} href={href} className={"kpi" + (alert ? " alert" : "")}>
              <span className="kpi-label">
                <Icon size={16} aria-hidden /> {label}
              </span>
              <strong>AED {aed(value)}</strong>
              <span className="kpi-sub">{note}</span>
            </Link>
          ))}
        </section>
      )}
      {d && !d.has_postings && (
        <Card title="Books are empty" badge={<Badge kind="live">Live</Badge>}>
          <Empty
            title="No financial transactions are posted yet"
            text={
              d.can_write
                ? "Start with opening balances at your cutover date, then record income, expenses and transfers. Every figure on this page comes from posted journals."
                : "The finance founder has not posted any transactions yet. Every figure on this page comes from posted journals."
            }
            action={d.can_write ? <button className="btn primary" onClick={() => record("opening")}>Enter opening balances</button> : undefined}
          />
        </Card>
      )}
      <div className="dash-row">
        <Card
          title="Revenue vs expenses"
          sub="Last six months · posted journals · AED"
          badge={<Badge kind="live">Live</Badge>}
          action={
            <button className="icon-btn" aria-label={table ? "Show chart" : "Show data table"} onClick={() => setTable(!table)}>
              {table ? <ChartSpline size={18} /> : <Table2 size={18} />}
            </button>
          }
        >
          {!d ? (
            <Skeleton className="chart" />
          ) : table ? (
            <div className="table-scroll">
              <table className="data">
                <caption className="sr-only">Revenue, expenses and profit by month, AED</caption>
                <thead>
                  <tr>
                    <th>Month</th>
                    <th className="num">Revenue</th>
                    <th className="num">Expenses</th>
                    <th className="num">Profit</th>
                  </tr>
                </thead>
                <tbody>
                  {d.trend.map((t) => (
                    <tr key={t.key}>
                      <td>{t.month}</td>
                      <td className="num">{aed(t.revenue)}</td>
                      <td className="num">{aed(t.expenses)}</td>
                      <td className="num">
                        <Money value={t.profit} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="chart" role="img" aria-label={"Revenue and expenses by month, " + d.trend[0]?.month + " to " + d.trend[d.trend.length - 1]?.month}>
              <Suspense fallback={<Skeleton className="chart" />}>
                <FinanceChart data={d.trend} />
              </Suspense>
            </div>
          )}
        </Card>
        <Card title="Not profit, but on the books" sub="Balances that are easy to confuse with income or cost">
          {!d ? (
            <Skeleton className="list" />
          ) : (
            <dl className="ledger-facts">
              <div>
                <dt>Operating cash in · {d.period}</dt>
                <dd>AED {aed(d.cash_received)}</dd>
                <small>Money actually received, gross of any reversed payments. Revenue is recognized separately.</small>
              </div>
              <div>
                <dt>Customer advances</dt>
                <dd>AED {aed(d.customer_advances)}</dd>
                <small>Liability until the work is earned.</small>
              </div>
              <div>
                <dt>Prepaid expenses</dt>
                <dd>AED {aed(d.prepaid)}</dd>
                <small>Asset, recognized month by month.</small>
              </div>
              <div>
                <dt>Unapplied customer credits</dt>
                <dd>AED {aed(d.customer_credits)}</dd>
                <small>Received but not matched to an item.</small>
              </div>
              <div>
                <dt>Estimated recurring costs</dt>
                <dd>AED {aed(d.recurring_estimate)} / month</dd>
                <small>
                  Subscriptions estimate, not a transaction. <Link href="/admin/subscriptions">Subscriptions</Link>
                </small>
              </div>
            </dl>
          )}
        </Card>
      </div>
      <div className="dash-row three">
        <Card title="Expense requests" sub={d ? `${d.pending_requests} awaiting finance · ${d.approved_unrecorded} approved to record` : ""} action={<Link href={financeLink("requests")} className="textlink">All requests</Link>}>
          {!d ? (
            <Skeleton className="list" />
          ) : d.pending_requests + d.approved_unrecorded === 0 ? (
            <p className="empty-inline">Nothing is waiting for finance.</p>
          ) : (
            <p className="lead-text">
              <FileCheck2 size={18} aria-hidden /> {d.pending_requests} request(s) need a decision.{" "}
              <Link href={financeLink("requests", "status=submitted")}>Review</Link>
            </p>
          )}
          {d && d.my_requests > 0 && <p className="muted small">You have {d.my_requests} open request(s) of your own.</p>}
        </Card>
        <Card title="Renewals due" sub="Next 30 days · reminders at 30, 15, 7 and 1 day" action={<Link href="/admin/subscriptions" className="textlink">Subscriptions</Link>}>
          {!d ? (
            <Skeleton className="list" />
          ) : !d.renewals.length ? (
            <p className="empty-inline">No renewals in the next 30 days.</p>
          ) : (
            <ul className="agenda">
              {d.renewals.slice(0, 5).map((r) => (
                <li key={r.id}>
                  <span className={"date-chip" + (r.days_left <= 7 ? " late" : "")}>{r.days_left < 0 ? "Expired" : r.days_left + " d"}</span>
                  <span>
                    <b>{r.name}</b>
                    <small>
                      {dubaiDate(r.renewal_date)} · est. AED {aed(r.amount)}
                    </small>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Periods" sub="Monthly periods lock in order">
          {!d ? (
            <Skeleton className="list" />
          ) : (
            <dl className="facts">
              <dt>Earliest open period</dt>
              <dd>{d.open_period ? dubaiDate(String(d.open_period.start_date)).replace(/^1 /, "") : "None yet"}</dd>
              <dt>Closed through</dt>
              <dd>{d.last_closed ? dubaiDate(d.last_closed) : "No period closed"}</dd>
            </dl>
          )}
          <Link href={financeLink("setup")} className="textlink">
            Manage periods
          </Link>
        </Card>
      </div>
      <Card title="Recent transactions" action={<Link href={financeLink("transactions")} className="textlink">All transactions</Link>} className="flush">
        {!d ? <Skeleton className="list" /> : !d.recent.length ? <p className="empty-inline pad">No transactions yet.</p> : <EventTable rows={d.recent as FinanceEvent[]} open={openEvent} />}
      </Card>
      {d && d.breakdown.some((b) => Number(b.amount) !== 0) && (
        <Card title={"Expenses by category · " + d.period}>
          <ul className="bars">
            {d.breakdown.filter((b) => Number(b.amount) !== 0).map((b) => {
              const max = Math.max(...d.breakdown.map((x) => Number(x.amount)), 1);
              return (
                <li key={b.category}>
                  <span>{b.category}</span>
                  <span className="bar" aria-hidden>
                    <i style={{ width: (Number(b.amount) / max) * 100 + "%" }} />
                  </span>
                  <b>AED {aed(b.amount)}</b>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
      {d && !d.can_write && (
        <p className="muted small">
          <Lock size={13} aria-hidden /> Posting, approvals, reconciliation and period close are restricted to the designated finance founder and enforced by the server.{" "}
          <button className="linkish" onClick={() => openRequest(0)} hidden>
            {" "}
          </button>
        </p>
      )}
    </>
  );
}

function EventTable({ rows, open }: { rows: FinanceEvent[]; open: (id: number) => void }) {
  return (
    <div className="table-scroll">
      <table className="data">
        <thead>
          <tr>
            <th>Number</th>
            <th>Date</th>
            <th>Type</th>
            <th>Description</th>
            <th className="hide-sm">Counterparty</th>
            <th className="hide-sm">Project</th>
            <th className="num">AED</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={r.reversed_by ? "reversed" : ""}>
              <td>
                <button className="rowlink linkish" onClick={() => open(r.id)}>
                  {r.number}
                </button>
              </td>
              <td>{dubaiDate(r.effective_date)}</td>
              <td>
                {kindLabel[r.kind] || r.kind}
                {r.reversed_by && <span className="status bad">Reversed</span>}
              </td>
              <td className="desc">{r.description}</td>
              <td className="hide-sm">{r.counterparty || "—"}</td>
              <td className="hide-sm">{r.project || "—"}</td>
              <td className="num">{aed(r.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- transactions ----------

function Transactions({ user, tick, openEvent }: ViewProps) {
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ page: String(page), size: "30", ...(kind ? { kind } : {}), ...(q ? { q } : {}), ...(start ? { start } : {}), ...(end ? { end } : {}) });
  const { data, error, retry } = useData<{ items: FinanceEvent[]; total: number }>("/events?" + query, user, tick);
  const pages = data ? Math.max(1, Math.ceil(data.total / 30)) : 1;
  const exportQuery = new URLSearchParams({ ...(kind ? { kind } : {}), ...(start ? { start } : {}), ...(end ? { end } : {}) });
  return (
    <>
      <div className="toolbar">
        <label className="find">
          <Search size={16} aria-hidden />
          <input type="search" aria-label="Search transactions" placeholder="Number, description or reference" value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} />
        </label>
        <select aria-label="Transaction type" value={kind} onChange={(e) => (setKind(e.target.value), setPage(1))}>
          <option value="">All types</option>
          {Object.entries(kindLabel).map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
        <label className="inline-date">
          From <input type="date" value={start} onChange={(e) => (setStart(e.target.value), setPage(1))} />
        </label>
        <label className="inline-date">
          To <input type="date" value={end} onChange={(e) => (setEnd(e.target.value), setPage(1))} />
        </label>
        <a className="btn ghost toolbar-end" href={"/api/erp/v1/finance/events.csv?" + exportQuery} download>
          <Download size={16} aria-hidden /> CSV
        </a>
      </div>
      <Card title="Posted transactions" sub={data ? data.total + " transaction(s)" : ""} badge={<Badge kind="live">Live</Badge>} className="flush">
        {error ? (
          <ErrorState message={error} retry={retry} />
        ) : !data ? (
          <Skeleton className="list" />
        ) : !data.items.length ? (
          <Empty title="No transactions match" text="Posted income, expenses, receipts, payments, transfers and journals appear here." />
        ) : (
          <EventTable rows={data.items} open={openEvent} />
        )}
      </Card>
      {pages > 1 && (
        <nav className="pager" aria-label="Transaction pages">
          <button className="btn ghost" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </button>
          <span>
            Page {page} of {pages}
          </span>
          <button className="btn ghost" disabled={page >= pages} onClick={() => setPage(page + 1)}>
            Next
          </button>
        </nav>
      )}
    </>
  );
}

function EventDetail({ id, user, tick, changed, say, onClose, openEvent }: ViewProps & { id: number; onClose: () => void }) {
  const { data: ev, error, retry } = useData<FinanceEvent>("/events/" + id, user, tick);
  const [reverse, setReverse] = useState(false);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  async function attach(file: File) {
    setBusy(true);
    try {
      await fin("/events/" + id + "/files", user, "POST", file, undefined, file.name);
      say("Evidence attached.");
      changed();
    } catch (e) {
      say((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  }
  const totals = ev?.lines?.reduce((t, l) => ({ d: t.d + Number(l.debit), c: t.c + Number(l.credit) }), { d: 0, c: 0 });
  return (
    <Modal title={ev ? `${ev.number} · ${kindLabel[ev.kind] || ev.kind}` : "Transaction"} onClose={onClose} wide>
      {error ? (
        <ErrorState message={error} retry={retry} />
      ) : !ev ? (
        <Skeleton className="list" />
      ) : (
        <div className="event-detail">
          <dl className="facts">
            <dt>Date</dt>
            <dd>{dubaiDate(ev.effective_date)}</dd>
            <dt>Description</dt>
            <dd>{ev.description || "—"}</dd>
            {ev.reference && (
              <>
                <dt>Reference</dt>
                <dd>{ev.reference}</dd>
              </>
            )}
            {ev.counterparty && (
              <>
                <dt>Counterparty</dt>
                <dd>{ev.counterparty}</dd>
              </>
            )}
            {ev.project && (
              <>
                <dt>Project</dt>
                <dd>{ev.project}</dd>
              </>
            )}
            <dt>Posted by</dt>
            <dd>
              {ev.prepared_by_name} · {dubaiDate(ev.posted_at)}
            </dd>
            {ev.reverses_number && (
              <>
                <dt>Reverses</dt>
                <dd>
                  <button className="linkish" onClick={() => openEvent(Number(ev.reverses))}>
                    {ev.reverses_number}
                  </button>
                </dd>
              </>
            )}
            {ev.reversed_by && (
              <>
                <dt>Reversed by</dt>
                <dd>
                  <button className="linkish" onClick={() => openEvent(Number(ev.reversed_by_id))}>
                    {ev.reversed_by}
                  </button>
                </dd>
              </>
            )}
            {ev.request_id && (
              <>
                <dt>Expense request</dt>
                <dd>
                  <Link href={requestLink(ev.request_id)}>Open request</Link>
                </dd>
              </>
            )}
          </dl>
          <h3 className="sub-head">Journal</h3>
          <div className="table-scroll">
            <table className="data compact">
              <thead>
                <tr>
                  <th>Account</th>
                  <th className="hide-sm">Detail</th>
                  <th className="num">Debit</th>
                  <th className="num">Credit</th>
                </tr>
              </thead>
              <tbody>
                {ev.lines?.map((l) => (
                  <tr key={l.id}>
                    <td>
                      {l.code} {l.account}
                    </td>
                    <td className="hide-sm muted">
                      {[l.counterparty, l.project, l.category, l.residual !== undefined ? "open AED " + aed(l.residual) : ""].filter(Boolean).join(" · ") || "—"}
                    </td>
                    <td className="num">{Number(l.debit) ? aed(l.debit) : ""}</td>
                    <td className="num">{Number(l.credit) ? aed(l.credit) : ""}</td>
                  </tr>
                ))}
              </tbody>
              {totals && (
                <tfoot>
                  <tr>
                    <th colSpan={2}>Total {totals.d === totals.c ? "· balanced" : ""}</th>
                    <th className="num">{aed(totals.d)}</th>
                    <th className="num">{aed(totals.c)}</th>
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
          {!!ev.settlements?.length && (
            <>
              <h3 className="sub-head">Allocations</h3>
              <ul className="plain-list">
                {ev.settlements.map((s) => (
                  <li key={s.id}>
                    {s.reverses ? "Reversed allocation" : "Allocated"} AED {aed(String(s.amount))} with{" "}
                    <button className="linkish" onClick={() => openEvent(Number(s.other_event_id))}>
                      {String(s.other_number)}
                    </button>{" "}
                    on {dubaiDate(String(s.effective_date))}
                  </li>
                ))}
              </ul>
            </>
          )}
          {ev.prepaid && (
            <>
              <h3 className="sub-head">
                Prepaid schedule · recognized AED {aed(ev.prepaid.recognized)} · remaining AED {aed(ev.prepaid.remaining)}
              </h3>
              <div className="prepaid-months">
                {ev.prepaid.months.map((m) => (
                  <span key={m.month} className={"chip" + (m.recognized ? " done" : m.due ? " due" : "")} title={m.recognized ? "Recognized" : m.due ? "Due" : "Future"}>
                    {m.month} · {aed(m.amount)}
                  </span>
                ))}
              </div>
            </>
          )}
          <h3 className="sub-head">Evidence</h3>
          {ev.files?.length ? (
            <ul className="plain-list">
              {ev.files.map((f) => (
                <li key={f.id}>
                  <Paperclip size={14} aria-hidden /> <a href={"/api/erp/v1/finance/files/" + f.id}>{String(f.name)}</a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted small">No evidence attached.</p>
          )}
          {user.canWriteFinance && (
            <div className="form-actions">
              <input ref={fileInput} type="file" hidden accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => e.target.files?.[0] && attach(e.target.files[0])} />
              <button className="btn ghost" disabled={busy} onClick={() => fileInput.current?.click()}>
                <Paperclip size={16} aria-hidden /> Attach evidence
              </button>
              {!ev.reversed_by && ev.kind !== "reversal" && (
                <button className="btn danger" onClick={() => setReverse(true)}>
                  <Undo2 size={16} aria-hidden /> Reverse
                </button>
              )}
            </div>
          )}
        </div>
      )}
      {reverse && ev && (
        <ReverseForm
          user={user}
          event={ev}
          onClose={() => setReverse(false)}
          onSaved={() => {
            setReverse(false);
            say(ev.number + " reversed. The original stays in the ledger.");
            changed();
          }}
        />
      )}
    </Modal>
  );
}

// ---------- expense requests ----------

function Requests(props: ViewProps & { create: () => void }) {
  return (
    <>
      <RequestList {...props} />
      <Reimbursements {...props} />
    </>
  );
}

type OwedItem = { id: number; number: string; effective_date: string; description: string; original: string; residual: string };
type Owed = { user_id: number; name: string; outstanding: string; reimbursed_to_date: string; items: OwedItem[] };

/** What the company owes each founder for personal payments. Recorded once as an expense; paying it
 * back (fully or partly) only settles the founder's balance. */
function Reimbursements({ user, tick, changed, say, accounts }: ViewProps) {
  const { data, error, retry } = useData<{ founders: Owed[]; total_outstanding: string }>("/reimbursements", user, tick);
  const [pay, setPay] = useState<Owed>();
  const [v, setV] = useState({ amount: "", cash_account_id: "", reference: "", date: dubaiToday() });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const cash = accounts.filter((a) => (a.control === "cash" || a.control === "bank") && a.active);
  function open(f: Owed) {
    setPay(f);
    setProblem("");
    setV({ amount: f.outstanding, cash_account_id: String(cash.find((a) => a.control === "bank")?.id ?? cash[0]?.id ?? ""), reference: "", date: dubaiToday() });
  }
  async function submit() {
    if (!pay) return;
    if (!validAmount(v.amount)) return setProblem("Enter a positive amount.");
    if (Number(cleanAmount(v.amount)) > Number(pay.outstanding)) return setProblem("The amount exceeds what is owed.");
    setBusy(true);
    setProblem("");
    try {
      const r = await fin<{ number: string; outstanding: string }>("/reimbursements", user, "POST", {
        user_id: pay.user_id, date: v.date, cash_account_id: Number(v.cash_account_id), amount: cleanAmount(v.amount), reference: v.reference.trim(),
      });
      say(`Reimbursement ${r.number} recorded. Still owed to ${pay.name}: AED ${aed(r.outstanding)}.`);
      setPay(undefined);
      changed();
    } catch (e) {
      setProblem((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card title="Founder reimbursements" sub="Personal payments recorded as owed to each founder, and what has been paid back." badge={<Badge kind="live">Live</Badge>} className="flush">
      {error ? (
        <ErrorState message={error} retry={retry} />
      ) : !data ? (
        <Skeleton className="list" />
      ) : (
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Founder</th>
                <th className="hide-sm">Open items</th>
                <th className="num hide-sm">Reimbursed to date</th>
                <th className="num">Owed (AED)</th>
                {user.canWriteFinance && <th aria-label="Actions" />}
              </tr>
            </thead>
            <tbody>
              {data.founders.map((f) => (
                <tr key={f.user_id}>
                  <td>{f.name}</td>
                  <td className="hide-sm">
                    {f.items.length ? f.items.map((i) => `${i.number} · AED ${aed(i.residual)}`).join(", ") : <span className="muted">None</span>}
                  </td>
                  <td className="num hide-sm">{aed(f.reimbursed_to_date)}</td>
                  <td className="num">{aed(f.outstanding)}</td>
                  {user.canWriteFinance && (
                    <td className="row-actions">
                      {Number(f.outstanding) > 0 && (
                        <button className="btn" onClick={() => open(f)}>
                          <HandCoins size={16} aria-hidden /> Reimburse
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pay && (
        <Modal title={"Reimburse " + pay.name} onClose={() => setPay(undefined)} busy={busy}>
          <form className="form-grid" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <p className="wide muted">Owed: AED {aed(pay.outstanding)}. A partial amount settles the oldest items first.</p>
            <Field label="Amount (AED)" required><input inputMode="decimal" value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} required /></Field>
            <Field label="Date" required><input type="date" value={v.date} max={dubaiToday()} onChange={(e) => setV({ ...v, date: e.target.value })} required /></Field>
            <Field label="Paid from" required>
              <select value={v.cash_account_id} onChange={(e) => setV({ ...v, cash_account_id: e.target.value })} required>
                {cash.map((a) => <option key={a.id} value={a.id}>{a.code} {a.name}</option>)}
              </select>
            </Field>
            <Field label="Reference" required hint="Bank transfer or cash voucher reference."><input value={v.reference} maxLength={80} onChange={(e) => setV({ ...v, reference: e.target.value })} required /></Field>
            {problem && <p className="form-error wide" role="alert">{problem}</p>}
            <div className="form-actions wide">
              <button type="button" className="btn" onClick={() => setPay(undefined)} disabled={busy}>Cancel</button>
              <button className="btn primary" disabled={busy}>{busy ? "Recording…" : "Record reimbursement"}</button>
            </div>
          </form>
        </Modal>
      )}
    </Card>
  );
}

function RequestList({ user, tick, openRequest, create }: ViewProps & { create: () => void }) {
  const path = useLocation();
  const initial = new URLSearchParams(path.split("?")[1] || "").get("status") || (user.canWriteFinance ? "submitted" : "mine");
  const [filter, setFilter] = useState(initial);
  const query = filter === "mine" ? "?mine=true" : filter === "all" ? "" : "?status=" + filter;
  const { data, error, retry } = useData<{ items: ExpenseRequest[]; total: number }>("/requests" + query, user, tick);
  const filters: [string, string][] = [
    ["mine", "Mine"],
    ["submitted", "Awaiting finance"],
    ["approved", "Approved · to record"],
    ["returned", "Returned"],
    ["recorded", "Recorded"],
    ["all", "All"],
  ];
  return (
    <>
      <div className="toolbar">
        <span className="seg wrap" role="group" aria-label="Request status">
          {filters.map(([k, l]) => (
            <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}>
              {l}
            </button>
          ))}
        </span>
        <button className="btn primary toolbar-end" onClick={create}>
          <Plus size={16} aria-hidden /> New request
        </button>
      </div>
      <Card
        title="Expense requests"
        sub="Founders submit; only the finance founder approves and records. Approval alone posts nothing."
        badge={<Badge kind="live">Live</Badge>}
        className="flush"
      >
        {error ? (
          <ErrorState message={error} retry={retry} />
        ) : !data ? (
          <Skeleton className="list" />
        ) : !data.items.length ? (
          <Empty title="No requests here" text="Submit a request for anything you paid or need finance to pay." action={<button className="btn" onClick={create}>New request</button>} />
        ) : (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Request</th>
                  <th className="hide-sm">Claimant</th>
                  <th>Date</th>
                  <th>Status</th>
                  <th className="num">AED</th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <button className="rowlink linkish" onClick={() => openRequest(r.id)}>
                        {r.title}
                      </button>
                      <small className="muted block-sm">
                        {r.category}
                        {r.project ? " · " + r.project : ""}
                        {r.paid_by === "claimant" ? " · reimburse" : ""}
                      </small>
                    </td>
                    <td className="hide-sm">{r.claimant}</td>
                    <td>{dubaiDate(r.expense_date)}</td>
                    <td>
                      <span className={"status " + statusClass(r.status)}>{statusLabel[r.status] || r.status}</span>
                    </td>
                    <td className="num">{aed(r.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

function RequestDetail({ id, user, tick, changed, say, onClose, accounts, categories, openEvent }: ViewProps & { id: number; onClose: () => void }) {
  const { data: r, error, retry } = useData<ExpenseRequest>("/requests/" + id, user, tick);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState(false);
  const [record, setRecord] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const mine = r?.claimant_id === user.id;
  const seat = user.canWriteFinance;
  async function act(action: string) {
    if (!r) return;
    setBusy(true);
    try {
      await fin(`/requests/${r.id}/${action}`, user, "POST", { version: r.version, note });
      say(
        {
          submit: "Request submitted to finance.",
          withdraw: "Request withdrawn.",
          approve: "Approved. Record it to post the expense.",
          reject: "Request rejected.",
          return: "Returned to the claimant.",
        }[action] || "Saved.",
      );
      setNote("");
      changed();
    } catch (e) {
      say((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  }
  async function attach(file: File) {
    setBusy(true);
    try {
      await fin("/requests/" + id + "/files", user, "POST", file, undefined, file.name);
      say("Receipt attached.");
      changed();
    } catch (e) {
      say((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={r ? r.title : "Expense request"} onClose={onClose} busy={busy} wide>
      {error ? (
        <ErrorState message={error} retry={retry} />
      ) : !r ? (
        <Skeleton className="list" />
      ) : (
        <div className="event-detail">
          <p>
            <span className={"status " + statusClass(r.status)}>{statusLabel[r.status] || r.status}</span>{" "}
            {r.self_approved && <span className="status warn">Self-approved by the finance founder</span>}
          </p>
          <dl className="facts">
            <dt>Amount</dt>
            <dd>AED {aed(r.amount)}</dd>
            <dt>Claimant</dt>
            <dd>{r.claimant}</dd>
            <dt>Expense date</dt>
            <dd>{dubaiDate(r.expense_date)}</dd>
            <dt>Category</dt>
            <dd>
              {r.category}
              {r.misc ? " · miscellaneous" : ""}
            </dd>
            <dt>Paid by</dt>
            <dd>{r.paid_by === "claimant" ? "Claimant personally (reimbursement)" : "Company · " + (r.supplier || "supplier not named")}</dd>
            {r.project && (
              <>
                <dt>Project</dt>
                <dd>{r.project}</dd>
              </>
            )}
            {r.description && (
              <>
                <dt>Details</dt>
                <dd>{r.description}</dd>
              </>
            )}
            {r.receipt_note && (
              <>
                <dt>Receipt note</dt>
                <dd>{r.receipt_note}</dd>
              </>
            )}
            {r.decision_note && (
              <>
                <dt>Finance note</dt>
                <dd>{r.decision_note}</dd>
              </>
            )}
            {r.event_number && (
              <>
                <dt>Posted as</dt>
                <dd>
                  <button className="linkish" onClick={() => openEvent(Number(r.event_id))}>
                    {r.event_number}
                  </button>
                </dd>
              </>
            )}
          </dl>
          <h3 className="sub-head">Receipts</h3>
          {r.files?.length ? (
            <ul className="plain-list">
              {r.files.map((f) => (
                <li key={f.id}>
                  <Paperclip size={14} aria-hidden /> <a href={"/api/erp/v1/finance/files/" + f.id}>{String(f.name)}</a>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted small">No receipt attached.</p>
          )}
          <h3 className="sub-head">Progress</h3>
          <ol className="timeline compact">
            {r.history?.map((h) => (
              <li key={h.id}>
                <b>{h.action.replace(".", " ")}</b> · {h.actor_name} · {dubaiDate(h.at)}
                {h.note && <span className="muted"> — {h.note}</span>}
              </li>
            ))}
          </ol>
          {(seat && r.status === "submitted") || (mine && ["draft", "returned", "submitted"].includes(r.status)) ? (
            <div className="field wide">
              <label className="field-contents">
                <span className="field-label">Note {seat && r.status === "submitted" ? "(required to return or reject)" : ""}</span>
                <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
              </label>
            </div>
          ) : null}
          <div className="form-actions">
            <input ref={fileInput} type="file" hidden accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => e.target.files?.[0] && attach(e.target.files[0])} />
            {(mine || seat) && !["rejected", "withdrawn"].includes(r.status) && (
              <button className="btn ghost" disabled={busy} onClick={() => fileInput.current?.click()}>
                <Paperclip size={16} aria-hidden /> Attach receipt
              </button>
            )}
            {mine && ["draft", "returned"].includes(r.status) && (
              <>
                <button className="btn" disabled={busy} onClick={() => setEdit(true)}>
                  Edit
                </button>
                <button className="btn primary" disabled={busy} onClick={() => act("submit")}>
                  Submit to finance
                </button>
              </>
            )}
            {mine && ["draft", "returned", "submitted"].includes(r.status) && (
              <button className="btn ghost" disabled={busy} onClick={() => act("withdraw")}>
                Withdraw
              </button>
            )}
            {seat && r.status === "submitted" && (
              <>
                <button className="btn ghost" disabled={busy || note.trim().length < 3} onClick={() => act("return")}>
                  Return
                </button>
                <button className="btn danger" disabled={busy || note.trim().length < 3} onClick={() => act("reject")}>
                  Reject
                </button>
                <button className="btn primary" disabled={busy} onClick={() => act("approve")}>
                  <Check size={16} aria-hidden /> Approve
                </button>
              </>
            )}
            {seat && r.status === "approved" && (
              <button className="btn primary" disabled={busy} onClick={() => setRecord(true)}>
                Record expense
              </button>
            )}
          </div>
        </div>
      )}
      {edit && r && (
        <RequestForm
          user={user}
          categories={categories}
          existing={r}
          onClose={() => setEdit(false)}
          onSaved={() => {
            setEdit(false);
            say("Request updated.");
            changed();
          }}
        />
      )}
      {record && r && (
        <RecordRequestForm
          user={user}
          req={r}
          accounts={accounts}
          onClose={() => setRecord(false)}
          onSaved={() => {
            setRecord(false);
            say("Expense posted from the request.");
            changed();
          }}
        />
      )}
    </Modal>
  );
}

// ---------- receivables, payables, advances, prepaid ----------

type Aging = { total: string; unapplied_total: string; buckets: Record<string, string>; items: OpenItem[]; unapplied: OpenItem[] };

function AgingCard({ title, data, kind, open, record, seat }: { title: string; data?: Aging; kind: "receivable" | "payable"; open: (id: number) => void; record: ViewProps["record"]; seat: boolean }) {
  return (
    <Card
      title={title}
      sub={data ? `AED ${aed(data.total)} outstanding · AED ${aed(data.unapplied_total)} unapplied` : ""}
      badge={<Badge kind="live">Live</Badge>}
      action={
        seat ? (
          <button className="btn ghost" onClick={() => record(kind === "receivable" ? "receipt" : "payment")}>
            {kind === "receivable" ? "Record receipt" : "Record payment"}
          </button>
        ) : undefined
      }
      className="flush"
    >
      {!data ? (
        <Skeleton className="list" />
      ) : (
        <>
          <dl className="aging">
            {["current", "1-30", "31-60", "61-90", "91+"].map((b) => (
              <div key={b} className={b !== "current" && Number(data.buckets[b]) ? "late" : ""}>
                <dt>{b === "current" ? "Not yet due" : b + " days"}</dt>
                <dd>{aed(data.buckets[b])}</dd>
              </div>
            ))}
          </dl>
          {!data.items.length && !data.unapplied.length ? (
            <p className="empty-inline pad">Nothing outstanding.</p>
          ) : (
            <div className="table-scroll">
              <table className="data">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>{kind === "receivable" ? "Customer" : "Supplier"}</th>
                    <th>Due</th>
                    <th className="num">Original</th>
                    <th className="num">Open</th>
                    {seat && <th />}
                  </tr>
                </thead>
                <tbody>
                  {[...data.items, ...data.unapplied].map((i) => (
                    <tr key={i.id}>
                      <td>
                        <button className="rowlink linkish" onClick={() => open(i.event_id as number)}>
                          {i.number}
                        </button>
                        <small className="muted block-sm">{i.description}</small>
                      </td>
                      <td>{i.counterparty}</td>
                      <td>
                        {i.bucket ? (
                          <span className={i.bucket === "current" ? "" : "late-text"}>
                            {dubaiDate(String(i.due_date || i.effective_date))}
                            {i.days_overdue ? ` · ${i.days_overdue} d late` : ""}
                          </span>
                        ) : (
                          <span className="status warn">Unapplied</span>
                        )}
                      </td>
                      <td className="num">{aed(i.original)}</td>
                      <td className="num">{aed(i.residual)}</td>
                      {seat && (
                        <td>
                          {i.bucket && (
                            <button className="btn ghost small" onClick={() => record(kind === "receivable" ? "receipt" : "payment", { counterparty_id: String(i.counterparty_id) })}>
                              {kind === "receivable" ? "Receive" : "Pay"}
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </Card>
  );
}

function OpenItems({ user, tick, openEvent, record, changed, say }: ViewProps) {
  const ar = useData<Aging>("/reports/aging-receivables", user, tick);
  const ap = useData<Aging>("/reports/aging-payables", user, tick);
  const adv = useData<{ counterparty_id: number; name: string; balance: string }[]>("/advances", user, tick);
  const pre = useData<(Row & { number: string; description: string; category: string; total: string; recognized: string; remaining: string; due_now: number; reversed: boolean })[]>("/prepaid", user, tick);
  const seat = user.canWriteFinance;
  async function recognize(id: number) {
    try {
      const r = await fin<{ posted: { number: string }[] }>("/prepaid/" + id + "/recognize", user, "POST", { through: new Date().toISOString().slice(0, 10) });
      say(`Recognized ${r.posted.length} month(s): ${r.posted.map((p) => p.number).join(", ")}.`);
      changed();
    } catch (e) {
      say((e as Error).message, true);
    }
  }
  if (ar.error) return <ErrorState message={ar.error} retry={ar.retry} />;
  return (
    <>
      <AgingCard title="Receivables" data={ar.data} kind="receivable" open={openEvent} record={record} seat={seat} />
      <AgingCard title="Payables" data={ap.data} kind="payable" open={openEvent} record={record} seat={seat} />
      <div className="dash-row">
        <Card title="Customer advances" sub="Received before the work is earned · liability" action={seat ? <button className="btn ghost" onClick={() => record("advance")}>Recognize</button> : undefined}>
          {!adv.data ? (
            <Skeleton className="list" />
          ) : !adv.data.length ? (
            <p className="empty-inline">No unearned advances.</p>
          ) : (
            <ul className="plain-list">
              {adv.data.map((a) => (
                <li key={a.counterparty_id}>
                  {a.name} · <b>AED {aed(a.balance)}</b>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Prepaid expenses" sub="Paid in advance · recognized monthly">
          {!pre.data ? (
            <Skeleton className="list" />
          ) : !pre.data.length ? (
            <p className="empty-inline">No prepaid schedules.</p>
          ) : (
            <ul className="plain-list">
              {pre.data.map((p) => (
                <li key={p.id} className="prepaid-row">
                  <span>
                    <button className="linkish" onClick={() => openEvent(Number(p.event_id))}>
                      {p.number}
                    </button>{" "}
                    {p.description} · {p.category}
                    <small className="muted block-sm">
                      AED {aed(p.recognized)} recognized of {aed(p.total)} · {aed(p.remaining)} remaining
                      {p.reversed ? " · reversed" : ""}
                    </small>
                  </span>
                  {seat && p.due_now > 0 && !p.reversed && (
                    <button className="btn ghost small" onClick={() => recognize(p.id)}>
                      Recognize {p.due_now} due
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}

// ---------- cash, bank and reconciliation ----------

function Banking({ user, tick, accounts, statement, record, changed, say }: ViewProps & { statement: number }) {
  const { data: statements, error, retry } = useData<(Row & { reference: string; account: string; start_date: string; end_date: string; closing: string; status: string; lines: number; matched: number })[]>("/statements", user, tick);
  const [importing, setImporting] = useState(false);
  const [adding, setAdding] = useState(false);
  const seat = user.canWriteFinance;
  if (statement) return <Reconcile id={statement} user={user} tick={tick} changed={changed} say={say} />;
  const cash = accounts.filter((a) => a.control === "cash" || a.control === "bank");
  return (
    <>
      <section className="account-tiles" aria-label="Cash and bank accounts">
        {cash.map((a) => (
          <Link key={a.id} className="kpi" href={financeLink("reports", "report=general-ledger&account=" + a.id)}>
            <span className="kpi-label">
              {a.control === "bank" ? <Landmark size={16} aria-hidden /> : <Wallet size={16} aria-hidden />} {a.code} {a.name}
            </span>
            <strong>AED {aed(a.balance)}</strong>
            <span className="kpi-sub">
              {a.bank_name ? a.bank_name + (a.account_mask ? " ··" + a.account_mask : "") : a.control === "cash" ? "Cash" : "Bank"}
              {!a.active ? " · inactive" : ""}
            </span>
          </Link>
        ))}
      </section>
      {seat && (
        <div className="toolbar">
          <button className="btn" onClick={() => record("transfer")}>
            <ArrowLeftRight size={16} aria-hidden /> Transfer
          </button>
          <button className="btn" onClick={() => setAdding(true)}>
            <Plus size={16} aria-hidden /> Bank account
          </button>
          <button className="btn primary toolbar-end" onClick={() => setImporting(true)}>
            Import statement
          </button>
        </div>
      )}
      <Card title="Bank reconciliation" sub="Match statement lines to posted cash lines, then finalize. Reconciliation never changes the ledger." badge={<Badge kind="live">Live</Badge>} className="flush">
        {error ? (
          <ErrorState message={error} retry={retry} />
        ) : !statements ? (
          <Skeleton className="list" />
        ) : !statements.length ? (
          <Empty title="No statements imported" text="Import a bank statement to reconcile it against the ledger." />
        ) : (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Statement</th>
                  <th>Account</th>
                  <th>Period</th>
                  <th className="num">Closing</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {statements.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <Link className="rowlink" href={financeLink("banking", "statement=" + s.id)}>
                        {s.reference}
                      </Link>
                    </td>
                    <td>{s.account}</td>
                    <td>
                      {dubaiDate(s.start_date)} – {dubaiDate(s.end_date)}
                    </td>
                    <td className="num">{aed(s.closing)}</td>
                    <td>
                      <span className={"status " + (s.status === "finalized" ? "ok" : "warn")}>
                        {s.status === "finalized" ? "Finalized" : `${s.matched}/${s.lines} matched`}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {importing && (
        <StatementForm
          user={user}
          accounts={accounts}
          onClose={() => setImporting(false)}
          onSaved={(id) => {
            setImporting(false);
            say("Statement imported.");
            changed();
            navigate(financeLink("banking", "statement=" + id));
          }}
        />
      )}
      {adding && (
        <AccountForm
          user={user}
          onClose={() => setAdding(false)}
          onSaved={() => {
            setAdding(false);
            say("Account created.");
            changed();
          }}
        />
      )}
    </>
  );
}

type StatementDetail = Row & {
  reference: string;
  account: string;
  start_date: string;
  end_date: string;
  opening: string;
  closing: string;
  status: string;
  lines: (Row & { value_date: string; description: string; reference: string; amount: string; match_id: number | null })[];
  matches: { id: number; bank_line_ids: number[]; cash_line_ids: number[] }[];
  matched_cash: (Row & { debit: string; credit: string; effective_date: string; number: string; description: string })[];
  summary: { book_balance: string; uncleared_total: string; adjusted_book_balance: string; statement_closing: string; difference: string; unmatched_bank_lines: number; ready: boolean; uncleared: (Row & { debit: string; credit: string; effective_date: string; number: string; description: string })[] };
};

function Reconcile({ id, user, tick, changed, say }: { id: number; user: User; tick: number; changed: () => void; say: ViewProps["say"] }) {
  const { data: st, error, retry } = useData<StatementDetail>("/statements/" + id, user, tick);
  const [bank, setBank] = useState<number[]>([]);
  const [cash, setCash] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const seat = user.canWriteFinance;
  if (error) return <ErrorState message={error} retry={retry} />;
  if (!st) return <Skeleton className="list" />;
  const open = st.status === "open";
  const signed = (l: { debit: string; credit: string }) => Number(l.debit) - Number(l.credit);
  const bankSum = st.lines.filter((l) => bank.includes(l.id)).reduce((s, l) => s + Number(l.amount), 0);
  const cashSum = st.summary.uncleared.filter((l) => cash.includes(l.id)).reduce((s, l) => s + signed(l), 0);
  const equal = Math.round(bankSum * 100) === Math.round(cashSum * 100) && cash.length > 0;
  const toggle = (list: number[], set: (v: number[]) => void, i: number) => set(list.includes(i) ? list.filter((x) => x !== i) : [...list, i]);
  async function post(path: string, body?: unknown, okText = "Saved.") {
    setBusy(true);
    try {
      await fin(path, user, "POST", body);
      say(okText);
      setBank([]);
      setCash([]);
      changed();
    } catch (e) {
      say((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  }
  const s = st.summary;
  return (
    <>
      <p>
        <Link href={financeLink("banking")} className="textlink back">
          ← Cash &amp; bank
        </Link>
      </p>
      <section className="metric-grid" aria-label="Reconciliation summary">
        {[
          ["Statement closing", s.statement_closing],
          ["Book balance", s.book_balance],
          ["Uncleared ledger items", s.uncleared_total],
          ["Difference", s.difference],
        ].map(([k, v]) => (
          <div key={k} className={"kpi" + (k === "Difference" && Number(v) !== 0 ? " alert" : "")}>
            <span className="kpi-label">{k}</span>
            <strong>AED {aed(v)}</strong>
          </div>
        ))}
      </section>
      <p className="muted small">
        {st.reference} · {st.account} · {dubaiDate(st.start_date)} – {dubaiDate(st.end_date)} · opening AED {aed(st.opening)}.{" "}
        {open ? "Select statement lines and the ledger lines that explain them, with equal totals." : "Finalized: matches are frozen."}
      </p>
      <div className="recon-grid">
        <Card title="Statement lines" sub={`${st.lines.filter((l) => !l.match_id).length} unmatched`} className="flush">
          <ul className="recon-list">
            {st.lines.map((l) => (
              <li key={l.id} className={l.match_id ? "matched" : ""}>
                <label>
                  <input type="checkbox" disabled={!open || !seat || !!l.match_id} checked={bank.includes(l.id) || !!l.match_id} onChange={() => toggle(bank, setBank, l.id)} aria-label={`Statement line ${l.description || l.reference} ${l.amount}`} />
                  <span>
                    {dubaiDate(l.value_date)} · {l.description || l.reference || "Line " + l.seq}
                  </span>
                  <Money value={l.amount} />
                </label>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Uncleared ledger lines" sub="Posted to this account up to the statement end" className="flush">
          {!s.uncleared.length ? (
            <p className="empty-inline pad">Every ledger line is matched.</p>
          ) : (
            <ul className="recon-list">
              {s.uncleared.map((l) => (
                <li key={l.id}>
                  <label>
                    <input type="checkbox" disabled={!open || !seat} checked={cash.includes(l.id)} onChange={() => toggle(cash, setCash, l.id)} aria-label={`Ledger line ${l.number} ${signed(l)}`} />
                    <span>
                      {dubaiDate(l.effective_date)} · {l.number} {l.description}
                    </span>
                    <Money value={signed(l)} />
                  </label>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      {open && seat && (
        <div className="toolbar recon-actions">
          <span aria-live="polite" className={equal ? "ok-text" : "muted"}>
            Selected statement AED {aed(bankSum)} · ledger AED {aed(cashSum)}
          </span>
          <button className="btn" disabled={busy || !equal} onClick={() => post(`/statements/${id}/matches`, { bank_line_ids: bank, cash_line_ids: cash }, "Matched.")}>
            Match selected
          </button>
          <button className="btn primary toolbar-end" disabled={busy || !s.ready} onClick={() => post(`/statements/${id}/finalize`, undefined, "Reconciliation finalized.")}>
            <Check size={16} aria-hidden /> Finalize
          </button>
        </div>
      )}
      {!!st.matches.length && (
        <Card title="Matches" className="flush">
          <ul className="recon-list">
            {st.matches.map((m) => (
              <li key={m.id}>
                <span>
                  {m.bank_line_ids.length} statement line(s) ↔{" "}
                  {st.matched_cash
                    .filter((c) => m.cash_line_ids.includes(c.id))
                    .map((c) => c.number)
                    .join(", ")}
                </span>
                {open && seat && (
                  <button className="btn ghost small" disabled={busy} onClick={() => post(`/matches/${m.id}/release`, undefined, "Match released.")}>
                    Unmatch
                  </button>
                )}
              </li>
            ))}
          </ul>
        </Card>
      )}
    </>
  );
}

// ---------- reports ----------

const reportList: [string, string, "range" | "asof"][] = [
  ["profit-and-loss", "Profit and loss", "range"],
  ["balance-sheet", "Balance sheet", "asof"],
  ["cash-flow", "Cash flow", "range"],
  ["trial-balance", "Trial balance", "range"],
  ["general-ledger", "General ledger", "range"],
  ["aging-receivables", "Receivables aging", "asof"],
  ["aging-payables", "Payables aging", "asof"],
  ["expense-breakdown", "Expense breakdown", "range"],
  ["project-profitability", "Project profitability", "range"],
];

type Report = Row & Record<string, unknown> & { provisional: boolean; start?: string; end?: string; as_of?: string };
type AmountRow = { code?: string; name?: string; amount: string };

function Reports({ user, tick, accounts, kind }: ViewProps & { kind: string }) {
  const path = useLocation();
  const qs = new URLSearchParams(path.split("?")[1] || "");
  const today = new Date().toISOString().slice(0, 10);
  const [start, setStart] = useState(today.slice(0, 8) + "01");
  const [end, setEnd] = useState(today);
  const [account, setAccount] = useState(qs.get("account") || String(accounts.find((a) => a.control === "bank")?.id || ""));
  useEffect(() => {
    if (qs.get("account")) setAccount(qs.get("account")!);
  }, [path]);
  const meta = reportList.find((r) => r[0] === kind) || reportList[0];
  const query = new URLSearchParams(meta[2] === "range" ? { start, end } : { as_of: end });
  if (kind === "general-ledger" && account) query.set("account_id", account);
  const ready = kind !== "general-ledger" || !!account;
  const { data, error, retry } = useData<Report>(ready ? `/reports/${meta[0]}?${query}` : "/overview", user, tick);
  const d = ready ? data : undefined;
  return (
    <>
      <div className="toolbar">
        <select aria-label="Report" value={meta[0]} onChange={(e) => navigate(financeLink("reports", "report=" + e.target.value))}>
          {reportList.map(([k, l]) => (
            <option key={k} value={k}>
              {l}
            </option>
          ))}
        </select>
        {meta[2] === "range" && (
          <label className="inline-date">
            From <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          </label>
        )}
        <label className="inline-date">
          {meta[2] === "range" ? "To" : "As of"} <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
        </label>
        {kind === "general-ledger" && (
          <select aria-label="Account" value={account} onChange={(e) => setAccount(e.target.value)}>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.code} {a.name}
              </option>
            ))}
          </select>
        )}
        <a className="btn ghost toolbar-end" href={`/api/erp/v1/finance/reports/${meta[0]}.csv?${query}`} download>
          <Download size={16} aria-hidden /> CSV
        </a>
      </div>
      <Card
        title={meta[1]}
        sub={"AED · Asia/Dubai · " + (meta[2] === "range" ? `${dubaiDate(start)} – ${dubaiDate(end)}` : "as of " + dubaiDate(end))}
        badge={d ? <Badge kind={d.provisional ? "warn" : "live"}>{d.provisional ? "Provisional · open period" : "Closed period"}</Badge> : undefined}
        className="flush report"
      >
        {error ? <ErrorState message={error} retry={retry} /> : !d ? <Skeleton className="list" /> : <ReportBody kind={meta[0]} d={d} />}
      </Card>
    </>
  );
}

function Lines({ rows, label, total }: { rows: AmountRow[]; label?: string; total?: [string, string] }) {
  return (
    <>
      {label && (
        <tr className="section">
          <th colSpan={2}>{label}</th>
        </tr>
      )}
      {rows.map((r, i) => (
        <tr key={(r.code || "") + i}>
          <td>
            {r.code ? r.code + " " : ""}
            {r.name}
          </td>
          <td className="num">
            <Money value={r.amount} />
          </td>
        </tr>
      ))}
      {total && (
        <tr className="total">
          <th>{total[0]}</th>
          <th className="num">
            <Money value={total[1]} strong />
          </th>
        </tr>
      )}
    </>
  );
}

function ReportBody({ kind, d }: { kind: string; d: Report }) {
  const g = (k: string) => d[k] as never;
  const empty = <p className="empty-inline pad">No posted activity for these dates.</p>;
  if (kind === "profit-and-loss")
    return (
      <div className="table-scroll">
        <table className="data statement">
          <tbody>
            <Lines label="Income" rows={g("income")} total={["Total income", String(d.total_income)]} />
            <Lines label="Direct project costs" rows={g("direct_costs")} total={["Gross profit", String(d.gross_profit)]} />
            <Lines label="Operating expenses" rows={g("operating_expenses")} total={["Total expenses", String(d.total_expenses)]} />
            <tr className="grand">
              <th>Net profit</th>
              <th className="num">
                <Money value={String(d.net_profit)} strong />
              </th>
            </tr>
          </tbody>
        </table>
      </div>
    );
  if (kind === "balance-sheet")
    return (
      <div className="table-scroll">
        <table className="data statement">
          <tbody>
            <Lines label="Current assets" rows={g("current_assets")} />
            <Lines label="Non-current assets" rows={g("non_current_assets")} total={["Total assets", String(d.total_assets)]} />
            <Lines label="Current liabilities" rows={g("current_liabilities")} />
            <Lines label="Non-current liabilities" rows={g("non_current_liabilities")} total={["Total liabilities", String(d.total_liabilities)]} />
            <Lines label="Equity" rows={g("equity")} total={["Total equity", String(d.total_equity)]} />
            <tr className="grand">
              <th>Liabilities and equity {d.balanced ? "· balances" : "· DOES NOT BALANCE"}</th>
              <th className="num">
                <Money value={String(d.total_liabilities_and_equity)} strong />
              </th>
            </tr>
          </tbody>
        </table>
        {Number(d.customer_credits) > 0 && <p className="muted small pad">Includes unapplied customer credits of AED {aed(String(d.customer_credits))} within receivables.</p>}
      </div>
    );
  if (kind === "cash-flow") {
    const cls = (k: string) => d[k] as { inflows: string; outflows: string; net: string };
    return (
      <div className="table-scroll">
        <table className="data statement">
          <thead>
            <tr>
              <th>Direct method</th>
              <th className="num">In</th>
              <th className="num">Out</th>
              <th className="num">Net</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Opening cash (incl. opening balances)</td>
              <td />
              <td />
              <td className="num">{aed(String(d.opening_cash))}</td>
            </tr>
            {["operating", "investing", "financing"].map((k) => (
              <tr key={k}>
                <td>{k[0].toUpperCase() + k.slice(1)} activities</td>
                <td className="num">{aed(cls(k).inflows)}</td>
                <td className="num">{aed(cls(k).outflows)}</td>
                <td className="num">
                  <Money value={cls(k).net} />
                </td>
              </tr>
            ))}
            <tr className="total">
              <th>Net change</th>
              <th />
              <th />
              <th className="num">
                <Money value={String(d.net_change)} strong />
              </th>
            </tr>
            <tr className="grand">
              <th>Closing cash {d.reconciles ? "· reconciles to ledger" : "· does not reconcile"}</th>
              <th />
              <th />
              <th className="num">
                <Money value={String(d.closing_cash)} strong />
              </th>
            </tr>
          </tbody>
        </table>
        <p className="muted small pad">Transfers between company accounts (AED {aed(String(d.internal_transfers))}) are excluded.</p>
      </div>
    );
  }
  if (kind === "trial-balance") {
    const rows = g("rows") as Row[] & Record<string, string>[];
    const t = d.totals as Record<string, string>;
    if (!rows.length) return empty;
    return (
      <div className="table-scroll">
        <table className="data">
          <thead>
            <tr>
              <th>Account</th>
              <th className="num hide-sm">Opening Dr</th>
              <th className="num hide-sm">Opening Cr</th>
              <th className="num">Debit</th>
              <th className="num">Credit</th>
              <th className="num">Closing Dr</th>
              <th className="num">Closing Cr</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r.code)}>
                <td>
                  {String(r.code)} {String(r.name)}
                </td>
                {["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"].map((k) => (
                  <td key={k} className={"num" + (k.startsWith("opening") ? " hide-sm" : "")}>
                    {Number(r[k]) ? aed(String(r[k])) : ""}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th>Total {d.balanced ? "· balanced" : "· NOT BALANCED"}</th>
              {["opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit"].map((k) => (
                <th key={k} className={"num" + (k.startsWith("opening") ? " hide-sm" : "")}>
                  {aed(t[k])}
                </th>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
    );
  }
  if (kind === "general-ledger") {
    const rows = g("rows") as (Row & Record<string, string>)[];
    const acct = d.account as { code: string; name: string };
    return (
      <div className="table-scroll">
        <table className="data">
          <caption className="caption">
            {acct.code} {acct.name} · opening AED {aed(String(d.opening))} · closing AED {aed(String(d.closing))} (debit positive)
          </caption>
          <thead>
            <tr>
              <th>Date</th>
              <th>Number</th>
              <th>Description</th>
              <th className="num">Debit</th>
              <th className="num">Credit</th>
              <th className="num">Balance</th>
            </tr>
          </thead>
          <tbody>
            {!rows.length && (
              <tr>
                <td colSpan={6} className="muted">
                  No postings in this range.
                </td>
              </tr>
            )}
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{dubaiDate(r.effective_date)}</td>
                <td>
                  <Link href={eventLink(Number(r.event_id))}>{r.number}</Link>
                </td>
                <td className="desc">
                  {r.description}
                  {r.counterparty ? " · " + r.counterparty : ""}
                </td>
                <td className="num">{Number(r.debit) ? aed(r.debit) : ""}</td>
                <td className="num">{Number(r.credit) ? aed(r.credit) : ""}</td>
                <td className="num">
                  <Money value={r.balance} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  if (kind.startsWith("aging")) {
    const a = d as unknown as Aging;
    return (
      <>
        <dl className="aging">
          {["current", "1-30", "31-60", "61-90", "91+"].map((b) => (
            <div key={b}>
              <dt>{b === "current" ? "Not yet due" : b + " days"}</dt>
              <dd>{aed(a.buckets[b])}</dd>
            </div>
          ))}
          <div>
            <dt>Unapplied</dt>
            <dd>{aed(a.unapplied_total)}</dd>
          </div>
        </dl>
        {!a.items.length && !a.unapplied.length ? (
          empty
        ) : (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Item</th>
                  <th>Counterparty</th>
                  <th>Due</th>
                  <th>Bucket</th>
                  <th className="num">Open</th>
                </tr>
              </thead>
              <tbody>
                {[...a.items, ...a.unapplied].map((i) => (
                  <tr key={i.id}>
                    <td>
                      <Link href={eventLink(Number(i.event_id))}>{i.number}</Link>
                    </td>
                    <td>{i.counterparty}</td>
                    <td>{i.due_date ? dubaiDate(i.due_date) : "—"}</td>
                    <td>{i.bucket || "unapplied"}</td>
                    <td className="num">{aed(i.residual)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </>
    );
  }
  if (kind === "expense-breakdown") {
    const rows = g("rows") as { category: string; accounts: string[]; amount: string }[];
    if (!rows.length) return empty;
    return (
      <div className="table-scroll">
        <table className="data">
          <thead>
            <tr>
              <th>Category</th>
              <th className="hide-sm">Accounts</th>
              <th className="num">AED</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.category}>
                <td>{r.category}</td>
                <td className="hide-sm muted">{r.accounts.join(", ")}</td>
                <td className="num">
                  <Money value={r.amount} />
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th colSpan={2}>Total</th>
              <th className="num">{aed(String(d.total))}</th>
            </tr>
          </tfoot>
        </table>
      </div>
    );
  }
  const rows = g("rows") as { project_id: number | null; project: string; income: string; costs: string; margin: string }[];
  if (!rows.length) return empty;
  return (
    <div className="table-scroll">
      <table className="data">
        <thead>
          <tr>
            <th>Project</th>
            <th className="num">Income</th>
            <th className="num">Costs</th>
            <th className="num">Margin</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.project_id ?? 0}>
              <td>{r.project_id ? <Link href={"/admin/projects?project=" + r.project_id}>{r.project}</Link> : r.project}</td>
              <td className="num">{aed(r.income)}</td>
              <td className="num">{aed(r.costs)}</td>
              <td className="num">
                <Money value={r.margin} />
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th>Total (equals company net profit)</th>
            <th className="num">{aed(String(d.total_income))}</th>
            <th className="num">{aed(String(d.total_costs))}</th>
            <th className="num">{aed(String(d.total_margin))}</th>
          </tr>
        </tfoot>
      </table>
      <p className="muted small pad">Project budgets are plans and never appear here. Logged hours are not costed.</p>
    </div>
  );
}

// ---------- chart, categories and periods ----------

function Setup({ user, tick, accounts, categories, changed, say }: ViewProps) {
  const { data: periods } = useData<(Row & { start_date: string; end_date: string; status: string; closed_by_name: string; closed_at: string | null; entries: number })[]>("/periods", user, tick);
  const [adding, setAdding] = useState<"" | "account" | "category">("");
  const [busy, setBusy] = useState(false);
  const seat = user.canWriteFinance;
  const firstOpen = periods?.filter((p) => p.status === "open").sort((a, b) => a.start_date.localeCompare(b.start_date))[0];
  async function close(id: number) {
    setBusy(true);
    try {
      const r = await fin<{ checks: { warnings: string[] } }>("/periods/" + id + "/close", user, "POST");
      say("Period closed." + (r.checks.warnings.length ? " Notes: " + r.checks.warnings.join("; ") : ""));
      changed();
    } catch (e) {
      say((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  }
  async function toggle(a: Account) {
    try {
      await fin("/accounts/" + a.id, user, "PATCH", { version: a.version, active: !a.active });
      changed();
    } catch (e) {
      say((e as Error).message, true);
    }
  }
  const groups: [string, Account["kind"]][] = [
    ["Assets", "asset"],
    ["Liabilities", "liability"],
    ["Equity", "equity"],
    ["Income", "income"],
    ["Expenses", "expense"],
  ];
  return (
    <>
      <Card
        title="Financial periods"
        sub="Monthly, created as you post. Close the earliest open month after it ends. Closed periods cannot reopen."
        badge={<Badge kind="live">Live</Badge>}
        className="flush"
      >
        {!periods ? (
          <Skeleton className="list" />
        ) : !periods.length ? (
          <p className="empty-inline pad">Periods appear with the first posting.</p>
        ) : (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Month</th>
                  <th>Status</th>
                  <th className="num">Entries</th>
                  <th className="hide-sm">Closed by</th>
                  {seat && <th />}
                </tr>
              </thead>
              <tbody>
                {periods.map((p) => (
                  <tr key={p.id}>
                    <td>{new Date(p.start_date + "T00:00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" })}</td>
                    <td>
                      <span className={"status " + (p.status === "closed" ? "ok" : "warn")}>
                        {p.status === "closed" ? (
                          <>
                            <Lock size={12} aria-hidden /> Closed
                          </>
                        ) : (
                          "Open · provisional"
                        )}
                      </span>
                    </td>
                    <td className="num">{p.entries}</td>
                    <td className="hide-sm">{p.closed_by_name ? `${p.closed_by_name} · ${dubaiDate(String(p.closed_at))}` : "—"}</td>
                    {seat && (
                      <td>
                        {firstOpen?.id === p.id && p.end_date < new Date().toISOString().slice(0, 10) && (
                          <button className="btn ghost small" disabled={busy} onClick={() => close(p.id)}>
                            Close period
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card
        title="Chart of accounts"
        sub="AED · balances as of today · classification freezes after the first posting"
        action={seat ? <button className="btn ghost" onClick={() => setAdding("account")}>New account</button> : undefined}
        className="flush"
      >
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Code</th>
                <th>Name</th>
                <th className="hide-sm">Control</th>
                <th className="num">Balance</th>
                {seat && <th />}
              </tr>
            </thead>
            {groups.map(([label, kind]) => (
              <tbody key={kind}>
                <tr className="section">
                  <th colSpan={seat ? 5 : 4}>{label}</th>
                </tr>
                {accounts
                  .filter((a) => a.kind === kind)
                  .map((a) => (
                    <tr key={a.id} className={a.active ? "" : "inactive"}>
                      <td>{a.code}</td>
                      <td>
                        {a.posted ? <Link href={financeLink("reports", "report=general-ledger&account=" + a.id)}>{a.name}</Link> : a.name}
                        {!a.active && <span className="status">Inactive</span>}
                      </td>
                      <td className="hide-sm muted">{a.control === "none" ? "—" : a.control}</td>
                      <td className="num">{aed(a.balance)}</td>
                      {seat && (
                        <td>
                          {!a.system && (
                            <button className="btn ghost small" onClick={() => toggle(a)}>
                              {a.active ? "Deactivate" : "Activate"}
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  ))}
              </tbody>
            ))}
          </table>
        </div>
        <p className="muted small pad">VAT accounts stay inactive until an approved VAT policy exists. No VAT is calculated in this phase.</p>
      </Card>
      <Card
        title="Expense categories"
        sub="Miscellaneous categories require a description and a receipt or documented exception"
        action={seat ? <button className="btn ghost" onClick={() => setAdding("category")}>New category</button> : undefined}
        className="flush"
      >
        <div className="table-scroll">
          <table className="data">
            <thead>
              <tr>
                <th>Category</th>
                <th>Posts to</th>
                <th>Rule</th>
              </tr>
            </thead>
            <tbody>
              {categories.map((c) => (
                <tr key={c.id} className={c.active ? "" : "inactive"}>
                  <td>
                    {c.name} <small className="muted">{c.code}</small>
                  </td>
                  <td>
                    {c.account_code} {c.account_name}
                  </td>
                  <td>{c.misc ? <span className="status warn">Miscellaneous · evidence required</span> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {adding === "account" && (
        <AccountForm
          user={user}
          onClose={() => setAdding("")}
          onSaved={() => {
            setAdding("");
            say("Account created.");
            changed();
          }}
        />
      )}
      {adding === "category" && (
        <CategoryForm
          user={user}
          accounts={accounts}
          onClose={() => setAdding("")}
          onSaved={() => {
            setAdding("");
            say("Category created.");
            changed();
          }}
        />
      )}
      <p className="muted small">
        <BookOpen size={13} aria-hidden /> Phase 5 adds quotations, invoices, credit notes and customer payments through the same posting gateway. <CalendarClock size={13} aria-hidden /> Fiscal year: January–December (pending finance sign-off).
      </p>
    </>
  );
}
