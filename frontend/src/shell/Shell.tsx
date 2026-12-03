import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import * as Dialog from "@radix-ui/react-dialog";
import {
  House,
  Users,
  FileText,
  FolderKanban,
  BriefcaseBusiness,
  Receipt,
  Landmark,
  Repeat,
  FolderClosed,
  ChartNoAxesCombined,
  Settings,
  ChevronsLeft,
  ChevronsRight,
  ChevronDown,
  Search,
  Bell,
  Plus,
  Sun,
  Moon,
  Menu as MenuIcon,
  X,
  LogOut,
  LockKeyhole,
  Ellipsis,
  UserPlus,
  Building2,
  CalendarClock,
  NotebookPen,
  MessageSquareText,
  TriangleAlert,
  ArrowRight,
  ListPlus,
  type LucideIcon,
} from "lucide-react";
import {
  api,
  currentNav,
  destinations,
  nav,
  role,
  type NavItem,
  type User,
} from "../data";
import {
  dubaiDate,
  dubaiToday,
  initials,
  recordLink,
  request,
  text,
  type Row,
  type Summary,
} from "../crm/model";
import { Link, navigate, useLocation } from "./router";
import { Menu } from "./Menu";
import { Sessions } from "../Sessions";
import { call, projectLink, type Delivery } from "../projects/api";
import { rep } from "../billing/api";
import { aed, eventLink, fin, requestLink, type Renewal } from "../finance/api";

type BillingNotice = { kind: string; severity: string; title: string; detail: string; href: string };
type Disclosure = { kind: string; at: string; actor: string; summary: string; request_id?: number; event_id?: number };
type FinanceAlerts = { renewals: Renewal[]; approvals: number; returned: number; transparency?: Disclosure[]; transparency_recent?: number };
const WEEK = 7 * 24 * 3600 * 1000;
/** Seat-holder actions every founder is told about: self-approvals, manual journals, opening balances, reversals. */
const recentDisclosures = (f?: FinanceAlerts) => (f?.transparency || []).filter((d) => Date.now() - Date.parse(d.at + (d.at.endsWith("Z") ? "" : "Z")) < WEEK);

export const icons: Record<string, LucideIcon> = {
  dashboard: House,
  crm: Users,
  quotations: FileText,
  projects: FolderKanban,
  workspace: BriefcaseBusiness,
  invoices: Receipt,
  accounts: Landmark,
  subscriptions: Repeat,
  documents: FolderClosed,
  reports: ChartNoAxesCombined,
  settings: Settings,
};

interface ShellState {
  user: User;
  dark: boolean;
  setDark: (v: boolean) => void;
  crm?: Summary;
  /** Live project figures for the signed-in founder (undefined while loading or when not permitted). */
  delivery?: Delivery;
  /** Renewal notices and expense-request counts for the bell. */
  finance?: FinanceAlerts;
  refreshCrm: () => void;
  openSessions: () => void;
}
const ShellContext = createContext<ShellState | null>(null);
export function useShell() {
  const value = useContext(ShellContext);
  if (!value) throw new Error("Shell context missing");
  return value;
}

/** Live create actions route into the CRM editor; others are labelled planned. */
// Inside CRM the create dialog opens over the current view or record, so cancelling returns there.
function createHref(href: string) {
  const target = new URL(href, location.origin);
  if (location.pathname !== target.pathname || !target.searchParams.has("create")) return href;
  const params = new URLSearchParams(location.search);
  params.set("create", target.searchParams.get("create") ?? "");
  return target.pathname + "?" + params;
}

export const createActions: {
  label: string;
  icon: LucideIcon;
  href?: string;
  planned?: string;
  /** Shown only to the designated finance founder. */
  seat?: boolean;
}[] = [
  { label: "New lead", icon: UserPlus, href: "/admin/crm?create=lead" },
  { label: "New client", icon: Building2, href: "/admin/crm?create=client" },
  {
    label: "New enquiry",
    icon: MessageSquareText,
    href: "/admin/crm?create=enquiry",
  },
  {
    label: "Record meeting",
    icon: NotebookPen,
    href: "/admin/crm?create=meeting",
  },
  {
    label: "Schedule follow-up",
    icon: CalendarClock,
    href: "/admin/crm?create=followup",
  },
  { label: "New quotation", icon: FileText, href: "/admin/quotations?new=1" },
  { label: "New project", icon: FolderKanban, href: "/admin/projects?create=project" },
  { label: "New task", icon: ListPlus, href: "/admin/projects?create=task" },
  { label: "Submit expense", icon: Receipt, href: "/admin/accounts?create=request" },
  { label: "New invoice", icon: Receipt, href: "/admin/invoices?new=1", seat: true },
  { label: "Record customer payment", icon: Landmark, href: "/admin/invoices?pay=1&view=payments", seat: true },
  { label: "Record transaction", icon: Landmark, href: "/admin/accounts?create=expense", seat: true },
];

function Sidebar({
  expanded,
  toggle,
  mobile,
  close,
  user,
  path,
}: {
  expanded: boolean;
  toggle: () => void;
  mobile?: boolean;
  close?: () => void;
  user: User;
  path: string;
}) {
  const active = currentNav(path.split("?")[0]);
  // The drawer is opened on demand, so its groups start expanded; the desktop rail only expands the active module.
  const [open, setOpen] = useState<Record<string, boolean>>(() =>
    mobile
      ? Object.fromEntries(nav.filter((n) => n.children).map((n) => [n.key, true]))
      : { [active.key]: true },
  );
  const { setDark, dark, openSessions } = useShell();
  const wide = expanded || mobile;
  async function logout() {
    await api("auth/logout", {
      method: "POST",
      headers: { "X-CSRF-Token": user.csrf },
    }).catch(() => undefined);
    location.replace("/admin/login");
  }
  const item = (n: NavItem) => {
    const Icon = icons[n.key];
    const current = active.key === n.key;
    const kids = wide && n.children;
    return (
      <li key={n.key}>
        <div className={"nav-row" + (current ? " current" : "")}>
          <Link
            href={"/admin/" + n.route}
            aria-current={current && !n.children ? "page" : undefined}
            aria-label={wide ? undefined : n.label}
            title={wide ? undefined : n.label}
            onClick={close}
            className="nav-link"
          >
            <Icon size={19} aria-hidden />
            {wide && <span>{n.label}</span>}
            {wide && n.status === "planned" && (
              <em className="soon">Planned</em>
            )}
          </Link>
          {kids && (
            <button
              className="nav-expand"
              aria-label={(open[n.key] ? "Collapse " : "Expand ") + n.label}
              aria-expanded={!!open[n.key]}
              onClick={() => setOpen({ ...open, [n.key]: !open[n.key] })}
            >
              <ChevronDown size={16} />
            </button>
          )}
        </div>
        {kids && open[n.key] && (
          <ul className="nav-children">
            {n.children!.map((c) => {
              const here =
                path === c.href ||
                (c.href === "/admin/crm" && path === "/admin/crm");
              return (
                <li key={c.href}>
                  <Link
                    href={c.href}
                    aria-current={here ? "page" : undefined}
                    onClick={close}
                  >
                    {c.label}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </li>
    );
  };
  return (
    <nav
      className={"sidebar" + (wide ? " wide" : " compact")}
      aria-label="Main navigation"
    >
      <div className="side-brand">
        {wide ? (
          <Link href="/admin/dashboard" className="brandlink" onClick={close}>
            <img
              src="/admin/brand/logo-compact-ivory.png"
              alt="Masara AI"
              width={150}
              height={40}
            />
            <span className="product">
              <b>MASARA OS</b>
              <small>Business Operating System</small>
            </span>
          </Link>
        ) : (
          <Link
            href="/admin/dashboard"
            className="brandlink"
            aria-label="Masara OS overview"
          >
            <img
              src="/admin/brand/mark-ivory.png"
              alt=""
              width={30}
              height={30}
            />
          </Link>
        )}
        {mobile ? (
          <button className="side-toggle" aria-label="Close navigation" onClick={close}>
            <X size={18} />
          </button>
        ) : (
          <button
            className="side-toggle"
            aria-label={expanded ? "Collapse sidebar" : "Expand sidebar"}
            aria-expanded={expanded}
            title={expanded ? "Collapse sidebar" : "Expand sidebar"}
            onClick={toggle}
          >
            {expanded ? <ChevronsLeft size={18} /> : <ChevronsRight size={18} />}
          </button>
        )}
      </div>
      <ul className="nav-list">{nav.map(item)}</ul>
      <div className="side-user">
        <span className="avatar" aria-hidden>
          {initials(user.name)}
        </span>
        {wide && (
          <span className="who">
            <b>{user.name}</b>
            <small>{role(user)}</small>
          </span>
        )}
        <Menu
          label="Account menu"
          align="up"
          trigger={<Ellipsis size={18} />}
          className="account-menu"
        >
          {(done) => (
            <>
              <div className="menu-head">
                <b>{user.name}</b>
                <small>{user.email}</small>
                <small>{role(user)}</small>
              </div>
              <Link role="menuitem" href="/admin/settings" onClick={done}>
                <Settings size={16} /> Settings
              </Link>
              <button
                role="menuitem"
                onClick={() => {
                  done();
                  openSessions();
                }}
              >
                <LockKeyhole size={16} /> Manage sessions
              </button>
              <button
                role="menuitem"
                onClick={() => {
                  setDark(!dark);
                  done();
                }}
              >
                {dark ? <Sun size={16} /> : <Moon size={16} />} Switch theme
              </button>
              <button role="menuitem" onClick={logout}>
                <LogOut size={16} /> Sign out
              </button>
            </>
          )}
        </Menu>
      </div>
    </nav>
  );
}

function Palette({ close, user }: { close: () => void; user: User }) {
  const [q, setQ] = useState("");
  const [records, setRecords] = useState<Row[]>([]);
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");
  const [cursor, setCursor] = useState(0);
  useEffect(() => {
    let live = true;
    setRecords([]);
    if (!q.trim()) {
      setState("idle");
      return;
    }
    setState("loading");
    const t = setTimeout(() => {
      const term = encodeURIComponent(q.trim());
      Promise.all([
        request<{ items: Row[] }>("search?q=" + term, user),
        call<{ items: Row[] }>("/search?q=" + term, user).catch(() => ({ items: [] as Row[] })),
        user.founder
          ? rep<{ items: Row[] }>("/search?q=" + term, user).catch(() => ({ items: [] as Row[] }))
          : Promise.resolve({ items: [] as Row[] }),
        user.canReadFinance
          ? fin<{ events: Row[]; subscriptions: Row[]; requests: Row[] }>("/search?q=" + term, user).catch(() => undefined)
          : Promise.resolve(undefined),
      ])
        .then(([crmHits, work, docs, money]) => {
          if (!live) return;
          setRecords([
            ...crmHits.items,
            ...work.items,
            ...docs.items
              .filter((r) => ["quotation", "invoice", "receipt", "credit_note"].includes(text(r, "kind")))
              .map((r) => ({ ...r, name: text(r, "label"), hint: text(r, "sub"), kind: "document" })),
            ...(money?.events || []).map((r) => ({ ...r, kind: "finance-event", name: text(r, "number") + " · " + text(r, "description"), hint: "AED " + aed(text(r, "amount")) })),
            ...(money?.requests || []).map((r) => ({ ...r, kind: "finance-request", name: text(r, "title"), hint: "AED " + aed(text(r, "amount")) })),
            ...(money?.subscriptions || []).map((r) => ({ ...r, kind: "subscription", name: text(r, "name"), hint: "Renews " + dubaiDate(text(r, "renewal_date")) })),
          ]);
          setState("idle");
        })
        .catch(() => live && setState("error"));
    }, 160);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q, user]);
  const places = destinations(q).flatMap((d) =>
    q.trim() && d.children
      ? [
          { label: d.label, href: "/admin/" + d.route, hint: d.status },
          ...d.children
            .filter((c) => c.label.toLowerCase().includes(q.trim().toLowerCase()))
            .map((c) => ({ label: c.label, href: c.href, hint: d.label })),
        ]
      : [{ label: d.label, href: "/admin/" + d.route, hint: d.status }],
  );
  const results = [
    ...places.map((p) => ({
      key: "nav" + p.href,
      label: p.label,
      href: p.href,
      hint: p.hint === "planned" ? "Planned module" : p.hint === "live" ? "Go to" : p.hint === "partial" ? "Go to" : p.hint,
    })),
    ...records.map((r) => {
      const kind = text(r, "kind");
      return {
        key: kind + r.id,
        label: text(r, "name"),
        href:
          kind === "document"
            ? text(r, "href")
            : kind === "project"
            ? projectLink(r.id)
            : kind === "finance-event"
              ? eventLink(r.id)
              : kind === "finance-request"
                ? requestLink(r.id)
                : kind === "subscription"
                  ? "/admin/subscriptions"
                  : kind === "task"
              ? projectLink(Number(r.project_id), "tasks") + "&task=" + r.id
              : recordLink(kind, r.id),
        hint:
          kind === "document"
            ? text(r, "hint")
            : kind === "lead"
            ? "Lead"
            : kind === "client"
              ? "Client"
              : kind === "finance-event"
                ? "Transaction · " + text(r, "hint")
                : kind === "finance-request"
                  ? "Expense request · " + text(r, "hint")
                  : kind === "subscription"
                    ? "Subscription · " + text(r, "hint")
                    : (kind === "project" ? "Project · " : "Task · ") + text(r, "hint"),
      };
    }),
  ];
  const go = (href: string) => {
    close();
    navigate(href);
  };
  return (
    <div className="palette">
      <label className="palette-input">
        <Search size={18} aria-hidden />
        <input
          autoFocus
          role="combobox"
          aria-expanded
          aria-controls="palette-results"
          aria-activedescendant={results[cursor] ? "pr-" + cursor : undefined}
          aria-label="Search workspace"
          placeholder="Search modules, clients, projects, tasks or finance…"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setCursor(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setCursor((cursor + 1) % Math.max(1, results.length));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setCursor(
                (cursor - 1 + results.length) % Math.max(1, results.length),
              );
            } else if (e.key === "Enter" && results[cursor]) {
              e.preventDefault();
              go(results[cursor].href);
            }
          }}
        />
        <kbd>Esc</kbd>
      </label>
      <ul id="palette-results" role="listbox" aria-label="Search results">
        {results.map((r, i) => (
          <li
            key={r.key}
            id={"pr-" + i}
            role="option"
            aria-selected={i === cursor}
            onMouseEnter={() => setCursor(i)}
            onClick={() => go(r.href)}
          >
            <span>{r.label}</span>
            <small>{r.hint}</small>
          </li>
        ))}
      </ul>
      <p className="palette-foot" aria-live="polite">
        {state === "loading"
          ? "Searching records…"
          : state === "error"
            ? "Search is unavailable. Retry in a moment."
            : !results.length
              ? "No matching modules or records."
              : "↑ ↓ to move · Enter to open · searches leads, clients, projects, tasks and finance"}
      </p>
    </div>
  );
}

function Notifications({ crm, delivery, finance, billing = [] }: { crm?: Summary; delivery?: Delivery; finance?: FinanceAlerts; billing?: BillingNotice[] }) {
  const items = crm?.reminders || [];
  const work = delivery?.reminders || [];
  const today = dubaiToday();
  return (
    <div className="notices">
      <p className="muted">
        Overdue items, CRM follow-ups and milestones due within seven days, your
        tasks due within two days, renewals at 30, 15, 7 and 1 day, and expense
        requests needing action. Reminders are internal and never sent outside
        MASARA OS.
      </p>
      {billing.length > 0 && (
        <>
          <h3 className="sub-head">Quotations and invoices</h3>
          <ul aria-label="Billing reminders">
            {billing.map((b) => (
              <li key={b.kind}>
                <Link href={b.href}>
                  <span className={"dot " + (b.severity === "warn" ? "late" : "")} aria-hidden />
                  <span>
                    <b>{b.title}</b>
                    <small>{b.detail}</small>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
      {finance && (finance.renewals.length > 0 || finance.approvals > 0 || finance.returned > 0) && (
        <>
          <h3 className="sub-head">Finance</h3>
          <ul aria-label="Finance reminders">
            {finance.approvals > 0 && (
              <li>
                <Link href="/admin/accounts?view=requests&status=submitted">
                  <span className="dot" aria-hidden />
                  <span>
                    <b>{finance.approvals} expense request(s) awaiting your decision</b>
                    <small>Finance approvals</small>
                  </span>
                </Link>
              </li>
            )}
            {finance.returned > 0 && (
              <li>
                <Link href="/admin/accounts?view=requests&status=returned">
                  <span className="dot late" aria-hidden />
                  <span>
                    <b>{finance.returned} of your requests returned for changes</b>
                    <small>Expense requests</small>
                  </span>
                </Link>
              </li>
            )}
            {finance.renewals.map((r) => (
              <li key={"renewal" + r.id}>
                <Link href="/admin/subscriptions">
                  <span className={"dot " + (r.days_left <= 7 ? "late" : "")} aria-hidden />
                  <span>
                    <b>{r.name} renews</b>
                    <small>
                      Subscription · est. AED {aed(r.amount)} · {r.stage}
                    </small>
                  </span>
                  <small className={r.days_left <= 7 ? "late-text" : ""}>
                    {r.days_left < 0 ? "Expired · " : r.days_left === 0 ? "Today · " : r.days_left + " d · "}
                    {dubaiDate(r.renewal_date)}
                  </small>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
      {finance?.transparency && finance.transparency.length > 0 && (
        <>
          <h3 className="sub-head">Finance seat activity</h3>
          <ul aria-label="Finance seat activity">
            {finance.transparency.map((d, i) => (
              <li key={d.kind + i}>
                <Link href={d.request_id ? requestLink(d.request_id) : d.event_id ? eventLink(d.event_id) : "/admin/accounts?view=items"}>
                  <span className={"dot " + (d.kind === "self_approved" || d.kind === "reversal" ? "late" : "")} aria-hidden />
                  <span>
                    <b>{d.summary}</b>
                    <small>{d.actor} · disclosed to every founder</small>
                  </span>
                  <small>{dubaiDate(d.at.slice(0, 10))}</small>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
      {work.length > 0 && (
        <>
          <h3 className="sub-head">Tasks and milestones</h3>
          <ul aria-label="Task and milestone reminders">
            {work.map((r) => {
              const late = !!r.due && r.due < today;
              return (
                <li key={r.kind + r.id}>
                  <Link
                    href={
                      r.kind === "task"
                        ? projectLink(r.project_id, "tasks") + "&task=" + r.id
                        : projectLink(r.project_id)
                    }
                  >
                    <span className={"dot " + (late ? "late" : "")} aria-hidden />
                    <span>
                      <b>{r.title}</b>
                      <small>
                        {r.kind === "task" ? "Task" : "Milestone"} · {r.project}
                      </small>
                    </span>
                    <small className={late ? "late-text" : ""}>
                      {late && <TriangleAlert size={13} aria-hidden />}
                      {late ? "Overdue · " : "Due "}
                      {r.due ? dubaiDate(r.due) : ""}
                    </small>
                  </Link>
                </li>
              );
            })}
          </ul>
          <h3 className="sub-head">CRM follow-ups</h3>
        </>
      )}
      {!crm && <div className="skeleton line" />}
      {crm && !items.length && (
        <p className="empty-inline">No follow-ups are due this week.</p>
      )}
      <ul>
        {items.map((r) => {
          const late = text(r, "due") < today;
          return (
            <li key={r.id}>
              <Link
                href={
                  r.lead_id
                    ? recordLink("lead", Number(r.lead_id))
                    : r.client_id
                      ? recordLink("client", Number(r.client_id))
                      : "/admin/crm?view=followups"
                }
              >
                <span className={"dot " + (late ? "late" : "")} aria-hidden />
                <span>
                  <b>{text(r, "subject")}</b>
                  <small>
                    {text(r, "lead_name") || text(r, "client_name") || "Internal"}
                  </small>
                </span>
                <small className={late ? "late-text" : ""}>
                  {late && <TriangleAlert size={13} aria-hidden />}
                  {late ? "Overdue · " : "Due "}
                  {dubaiDate(text(r, "due"))}
                </small>
              </Link>
            </li>
          );
        })}
      </ul>
      <Link href="/admin/crm?view=followups" className="textlink">
        All follow-ups <ArrowRight size={14} />
      </Link>
    </div>
  );
}

function crumbs(path: string) {
  const n = currentNav(path.split("?")[0]);
  const view = new URLSearchParams(path.split("?")[1] || "");
  const child = n.children?.find(
    (c) => c.href === path || (view.get("view") && c.href.endsWith("view=" + view.get("view"))),
  );
  const record = view.get("lead")
    ? "Lead"
    : view.get("client")
      ? "Client profile"
      : child && child.href !== "/admin/" + n.route
        ? child.label
        : "";
  return { module: n, record };
}

export function Shell({
  user,
  children,
}: {
  user: User;
  children: ReactNode;
}) {
  const path = useLocation();
  const [expanded, setExpanded] = useState(
    localStorage.getItem("masara-rail") !== "collapsed",
  );
  const [drawer, setDrawer] = useState(false);
  const [modal, setModal] = useState<"" | "search" | "alerts" | "sessions">("");
  const [dark, setDarkState] = useState(
    document.documentElement.dataset.theme === "dark",
  );
  const [crm, setCrm] = useState<Summary>();
  const [delivery, setDelivery] = useState<Delivery>();
  const [finance, setFinance] = useState<FinanceAlerts>();
  const [billing, setBilling] = useState<BillingNotice[]>([]);
  const [tick, setTick] = useState(0);
  const refreshCrm = useCallback(() => setTick((n) => n + 1), []);
  const searchButton = useRef<HTMLButtonElement>(null);
  const setDark = (v: boolean) => {
    setDarkState(v);
    document.documentElement.dataset.theme = v ? "dark" : "light";
    localStorage.setItem("masara-theme", v ? "dark" : "light");
  };
  useEffect(() => {
    let live = true;
    request<Summary>("overview", user)
      .then((s) => live && setCrm(s))
      .catch(() => undefined);
    call<Delivery>("/overview", user)
      .then((d) => live && setDelivery(d))
      .catch(() => undefined);
    if (user.canReadFinance)
      fin<FinanceAlerts>("/alerts", user)
        .then((f) => live && setFinance(f))
        .catch(() => undefined);
    if (user.founder)
      rep<{ items: BillingNotice[] }>("/notifications", user)
        .then((b) => live && setBilling(b.items))
        .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [user, tick, path]);
  useEffect(() => {
    const keys = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setModal("search");
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, []);
  useEffect(() => {
    setDrawer(false);
    setModal("");
  }, [path]);
  const { module, record } = crumbs(path);
  const alerts =
    (crm?.my_overdue || 0) +
    (crm?.my_upcoming || 0) +
    (delivery?.reminders.length || 0) +
    (finance ? finance.renewals.length + finance.approvals + finance.returned + (finance.transparency_recent ?? recentDisclosures(finance).length) : 0) +
    billing.length;
  const toggle = () => {
    localStorage.setItem("masara-rail", expanded ? "collapsed" : "expanded");
    setExpanded(!expanded);
  };
  const state: ShellState = {
    user,
    dark,
    setDark,
    crm,
    delivery,
    finance,
    refreshCrm,
    openSessions: () => setModal("sessions"),
  };
  return (
    <ShellContext.Provider value={state}>
      <div className={"app" + (expanded ? "" : " is-compact")}>
        <a href="#content" className="skip">
          Skip to content
        </a>
        <Sidebar
          expanded={expanded}
          toggle={toggle}
          user={user}
          path={path}
        />
        <Dialog.Root open={drawer} onOpenChange={setDrawer}>
          <Dialog.Portal>
            <Dialog.Overlay className="overlay" />
            <Dialog.Content className="drawer" aria-describedby={undefined}>
              <Dialog.Title className="sr-only">Navigation</Dialog.Title>
              <Sidebar
                expanded
                mobile
                toggle={toggle}
                close={() => setDrawer(false)}
                user={user}
                path={path}
              />
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
        <div className="workarea">
          <header className="topbar">
            <button
              className="icon-btn mobile-only"
              aria-label="Open navigation"
              onClick={() => setDrawer(true)}
            >
              <MenuIcon size={20} />
            </button>
            <nav aria-label="Breadcrumb" className="crumbs">
              <ol>
                <li className="hide-sm">Workspace</li>
                <li>
                  {record ? (
                    <Link href={"/admin/" + module.route}>{module.label}</Link>
                  ) : (
                    <span aria-current="page">{module.label}</span>
                  )}
                </li>
                {record && (
                  <li>
                    <span aria-current="page">{record}</span>
                  </li>
                )}
              </ol>
            </nav>
            <button
              ref={searchButton}
              className="searchbox"
              aria-label="Search workspace (Ctrl K)"
              onClick={() => setModal("search")}
            >
              <Search size={17} aria-hidden />
              <span>Search anything…</span>
              <kbd>Ctrl K</kbd>
            </button>
            <button
              className="icon-btn"
              aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
              title="Switch theme"
              onClick={() => setDark(!dark)}
            >
              {dark ? <Sun size={19} /> : <Moon size={19} />}
            </button>
            <button
              className="icon-btn bell"
              aria-label={
                "Notifications" + (alerts ? ", " + alerts + " reminders due" : "")
              }
              onClick={() => setModal("alerts")}
            >
              <Bell size={19} />
              {alerts > 0 && (
                <span className="badge-dot" aria-hidden>
                  {alerts > 9 ? "9+" : alerts}
                </span>
              )}
            </button>
            <Menu
              label="Create"
              className="create-menu"
              trigger={
                <span className="create-btn">
                  <Plus size={17} aria-hidden />
                  <span className="hide-sm">Create</span>
                  <ChevronDown size={15} aria-hidden className="hide-sm" />
                </span>
              }
            >
              {(done) =>
                createActions.filter((a) => !a.seat || user.canWriteFinance).map((a) =>
                  a.href ? (
                    <Link role="menuitem" key={a.label} href={createHref(a.href)} onClick={done}>
                      <a.icon size={16} aria-hidden /> {a.label}
                    </Link>
                  ) : (
                    <span
                      role="menuitem"
                      aria-disabled="true"
                      tabIndex={-1}
                      key={a.label}
                      className="disabled"
                    >
                      <a.icon size={16} aria-hidden /> {a.label}
                      <em className="soon">Planned · {a.planned}</em>
                    </span>
                  ),
                )
              }
            </Menu>
          </header>
          <main id="content" tabIndex={-1}>
            {children}
          </main>
        </div>
        <Dialog.Root
          open={!!modal}
          onOpenChange={(v) => {
            if (!v) setModal("");
          }}
        >
          <Dialog.Portal>
            <Dialog.Overlay className="overlay" />
            <Dialog.Content
              className={"dialog" + (modal === "search" ? " palette-dialog" : "")}
              aria-describedby={undefined}
            >
              <div className="dialog-head">
                <Dialog.Title>
                  {modal === "search"
                    ? "Search workspace"
                    : modal === "alerts"
                      ? "Notifications"
                      : "Active sessions"}
                </Dialog.Title>
                <Dialog.Close className="icon-btn" aria-label="Close">
                  <X size={18} />
                </Dialog.Close>
              </div>
              {modal === "search" && (
                <Palette user={user} close={() => setModal("")} />
              )}
              {modal === "alerts" && <Notifications crm={crm} delivery={delivery} finance={finance} billing={billing} />}
              {modal === "sessions" && <Sessions csrf={user.csrf} />}
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      </div>
    </ShellContext.Provider>
  );
}
