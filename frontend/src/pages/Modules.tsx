import { useEffect, useState } from "react";
import {
  Download,
  ArrowRight,
  KeyRound,
  ShieldCheck,
  LockKeyhole,
  Sun,
  Moon,
  CalendarClock,
} from "lucide-react";
import { currentNav, role } from "../data";
import { icons, useShell } from "../shell/Shell";
import { Link } from "../shell/router";
import { Badge, Card, Empty, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, recordLink, request, text, type List } from "../crm/model";
import { Sessions } from "../Sessions";

/** What each later module will deliver. Nothing here is presented as working. */
const plans: Record<string, string[]> = {
  quotations: [
    "Manually entered services, descriptions and prices (no service catalogue)",
    "Numbered revisions with VAT treatment snapshotted at issue",
    "Issue, acceptance and rejection reserved for the designated finance founder",
    "Branded A4 PDF preview",
  ],
  projects: [
    "Project creation from an accepted quotation",
    "Members, milestones, tasks and a keyboard-accessible board",
    "Daily progress, blockers and weekly work reports",
    "Project profitability from posted income and costs",
  ],
  invoices: [
    "Advance, milestone and final invoices from accepted quotations",
    "Receipts, partial settlement, credit notes and refunds",
    "Overdue tracking that reconciles to receivables",
  ],
  accounts: [
    "AED double-entry ledger with a protected posting gateway",
    "Expense requests submitted by founders and approved by the finance founder",
    "Bank reconciliation kept separate from revenue recognition",
    "Period close, trial balance, P&L, balance sheet and cash flow",
  ],
  subscriptions: [
    "Trade licence, hosting, domain and software subscriptions",
    "AI API usage with budgets, monthly and annual billing cycles",
    "Renewal dates, auto-renew status, receipts and internal reminders",
    "Estimated recurring costs kept separate from confirmed, finance-approved transactions; a scheduled renewal never posts an expense automatically",
  ],
  documents: [
    "Private files authorised through their parent record",
    "Quotation, invoice and receipt PDFs with immutable originals",
    "CRM attachments are already available on lead and client profiles",
  ],
};

export function Planned() {
  const n = currentNav();
  const Icon = icons[n.key];
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>{n.label}</h1>
          <p>Planned module · {n.phase}. Not available in Phase 2.</p>
        </div>
        <Badge kind="planned">Planned</Badge>
      </div>
      <section className="card planned-card">
        <Icon size={28} aria-hidden />
        <h2>What this module will provide</h2>
        <ul className="plan-list">
          {(plans[n.key] || []).map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
        <p className="card-note">
          Each later phase needs separate founder approval. No controls here
          create or change records.
        </p>
        <Link href="/admin/dashboard" className="textlink">
          Return to overview <ArrowRight size={14} />
        </Link>
      </section>
    </div>
  );
}

export function MyWorkspace() {
  const { user, crm } = useShell();
  const [items, setItems] = useState<List>();
  useEffect(() => {
    request<List>("followups?state=open&size=50&owner_id=" + user.id, user)
      .then(setItems)
      .catch(() => setItems({ items: [], total: 0 }));
  }, [user]);
  const today = dubaiToday();
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>My Workspace</h1>
          <p>Your leads, follow-ups and reminders in one place.</p>
        </div>
      </div>
      <div className="dash-row">
        <Card
          title="My open follow-ups"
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
                    <span className={"date-chip" + (late ? " late" : "")}>
                      {dubaiDate(text(r, "due")).replace(/ \d{4}$/, "")}
                    </span>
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
        <Card title="My pipeline" badge={<Badge kind="live">Live</Badge>}>
          {!crm ? (
            <Skeleton className="list" />
          ) : (
            <dl className="stat-list">
              <div>
                <dt>Open leads assigned to me</dt>
                <dd>{crm.my_active}</dd>
              </div>
              <div>
                <dt>Follow-ups due within 7 days</dt>
                <dd>{crm.my_upcoming}</dd>
              </div>
              <div>
                <dt>Overdue follow-ups</dt>
                <dd className={crm.my_overdue ? "late-text" : ""}>{crm.my_overdue}</dd>
              </div>
            </dl>
          )}
          <Link href={"/admin/crm?view=leads&owner_id=" + user.id} className="textlink">
            My leads <ArrowRight size={14} />
          </Link>
        </Card>
      </div>
      <section className="card planned-card slim">
        <CalendarClock size={22} aria-hidden />
        <div>
          <h2>
            Internal meetings, personal reminders and project tasks{" "}
            <Badge kind="planned">Planned</Badge>
          </h2>
          <p className="muted">
            Client meetings and follow-ups are live in CRM. Internal meetings
            not tied to a client can already be recorded under CRM → Meetings.
            Project tasks arrive with Phase 3.
          </p>
        </div>
      </section>
    </div>
  );
}

export function Reports() {
  const exports = [
    ["Leads (CSV)", "/api/erp/v1/crm/leads.csv", "All unarchived leads with owner, stage, source and estimate"],
    ["Clients (CSV)", "/api/erp/v1/crm/clients.csv", "Client directory with type, status and contact details"],
    ["CRM activity (CSV)", "/api/erp/v1/crm/activity.csv", "Complete activity record: enquiries, meetings, decisions, follow-ups, stage and ownership changes"],
  ];
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Reports &amp; Analytics</h1>
          <p>CRM exports are available now. Financial and delivery reports follow their modules.</p>
        </div>
      </div>
      <div className="dash-row">
        <Card title="CRM exports" badge={<Badge kind="live">Live</Badge>}>
          <ul className="export-list">
            {exports.map(([label, href, note]) => (
              <li key={href}>
                <span>
                  <b>{label}</b>
                  <small>{note}</small>
                </span>
                <a className="btn" href={href} download>
                  <Download size={16} aria-hidden /> Download
                </a>
              </li>
            ))}
          </ul>
          <p className="card-note">
            Exports apply your current permissions on the server, are recorded
            in the audit log and neutralise spreadsheet formulas.
          </p>
        </Card>
        <Card title="Planned report families" badge={<Badge kind="planned">Planned</Badge>}>
          <ul className="plan-list">
            <li>Sales conversion and lead performance by cohort, owner and source</li>
            <li>Daily and weekly work reports (Phase 3)</li>
            <li>Monthly finance pack, outstanding invoices and expense breakdown</li>
            <li>Project profitability, GL, trial balance, P&amp;L, balance sheet and cash flow</li>
            <li>PDF and XLSX outputs sharing filters and totals with the screen</li>
          </ul>
        </Card>
      </div>
    </div>
  );
}

export function SettingsPage() {
  const { user, dark, setDark } = useShell();
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <p>Profile, appearance and session security.</p>
        </div>
      </div>
      <div className="dash-row">
        <Card title="Profile">
          <dl className="stat-list">
            <div>
              <dt>Name</dt>
              <dd>{user.name}</dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd>{user.email}</dd>
            </div>
            <div>
              <dt>Role</dt>
              <dd>{role(user)}</dd>
            </div>
            <div>
              <dt>Financial authority</dt>
              <dd>{user.canWriteFinance ? "Designated finance founder" : "Read-only"}</dd>
            </div>
          </dl>
          <p className="card-note">
            Technical administration confers no financial editing authority.
            Roles and the finance designation cannot be changed from the browser.
          </p>
        </Card>
        <Card title="Appearance">
          <div className="seg" role="group" aria-label="Theme">
            <button aria-pressed={!dark} onClick={() => setDark(false)}>
              <Sun size={16} aria-hidden /> Light
            </button>
            <button aria-pressed={dark} onClick={() => setDark(true)}>
              <Moon size={16} aria-hidden /> Dark
            </button>
          </div>
        </Card>
      </div>
      <div className="dash-row">
        <Card title="Active sessions">
          <Sessions csrf={user.csrf} />
        </Card>
        <Card title="Account security" badge={<Badge kind="planned">Planned</Badge>}>
          <ul className="plan-list icons">
            <li>
              <KeyRound size={16} aria-hidden /> Password reset works today through a
              custodian-issued, single-use recovery code.
            </li>
            <li>
              <ShieldCheck size={16} aria-hidden /> Two-factor authentication: the
              session flow is ready for a challenge step before production.
            </li>
            <li>
              <LockKeyhole size={16} aria-hidden /> Self-service password change,
              encrypted backups and recovery drills are required before production.
            </li>
          </ul>
        </Card>
      </div>
    </div>
  );
}
