import {
  Download,
  ArrowRight,
  KeyRound,
  ShieldCheck,
  LockKeyhole,
  Sun,
  Moon,
} from "lucide-react";
import { currentNav, role } from "../data";
import { icons, useShell } from "../shell/Shell";
import { Link } from "../shell/router";
import { Badge, Card } from "../components/ui/states";
import { Sessions } from "../Sessions";

/** What each later module will deliver. Nothing here is presented as working. */
const plans: Record<string, string[]> = {
  quotations: [
    "Manually entered services, descriptions and prices (no service catalogue)",
    "Numbered revisions with VAT treatment snapshotted at issue",
    "Issue, acceptance and rejection reserved for the designated finance founder",
    "Branded A4 PDF preview",
  ],
  invoices: [
    "Advance, milestone and final invoices from accepted quotations",
    "Receipts, partial settlement, credit notes and refunds",
    "Overdue tracking that reconciles to receivables",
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

export function Reports() {
  const crmExports = [
    ["Leads (CSV)", "/api/erp/v1/crm/leads.csv", "All unarchived leads with owner, stage, source and estimate"],
    ["Clients (CSV)", "/api/erp/v1/crm/clients.csv", "Client directory with type, status and contact details"],
    ["CRM activity (CSV)", "/api/erp/v1/crm/activity.csv", "Complete activity record: enquiries, meetings, decisions, follow-ups, stage and ownership changes"],
  ];
  const deliveryExports = [
    ["Projects (CSV)", "/api/erp/v1/projects/projects.csv", "Projects with client, lead, status, health, progress, planned budget and hours"],
    ["Tasks (CSV)", "/api/erp/v1/projects/tasks.csv?state=all", "Every live task with project, assignee, status, priority and deadline"],
    ["Weekly work report (CSV)", "/api/erp/v1/projects/reports/weekly.csv", "This week per founder: completed, open, overdue, hours, updates and blockers"],
  ];
  const month = new Date().toISOString().slice(0, 8) + "01";
  const day = new Date().toISOString().slice(0, 10);
  const range = "start=" + month + "&end=" + day;
  const f = "/api/erp/v1/finance/";
  const financeExports = [
    ["Profit and loss (CSV)", f + "reports/profit-and-loss.csv?" + range, "Month to date: income, direct costs, operating expenses and net profit"],
    ["Balance sheet (CSV)", f + "reports/balance-sheet.csv?as_of=" + day, "Assets, liabilities and equity as of today, with computed earnings"],
    ["Cash flow (CSV)", f + "reports/cash-flow.csv?" + range, "Direct method: operating, investing and financing, excluding internal transfers"],
    ["Trial balance (CSV)", f + "reports/trial-balance.csv?" + range, "Opening, movement and closing debit and credit per account"],
    ["Receivables aging (CSV)", f + "reports/aging-receivables.csv?as_of=" + day, "Open customer items by due-date bucket"],
    ["Payables aging (CSV)", f + "reports/aging-payables.csv?as_of=" + day, "Open supplier items by due-date bucket"],
    ["Expense breakdown (CSV)", f + "reports/expense-breakdown.csv?" + range, "Posted expenses by category, month to date"],
    ["Project profitability (CSV)", f + "reports/project-profitability.csv?" + range, "Posted income and costs per project; budgets are excluded"],
    ["Transactions (CSV)", f + "events.csv", "Every posted transaction, including reversals"],
    ["Subscriptions (CSV)", f + "subscriptions.csv", "Subscriptions with estimated costs, renewal dates and recorded payments"],
  ];
  const list = (rows: string[][]) => (
    <ul className="export-list">
      {rows.map(([label, href, note]) => (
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
  );
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Reports &amp; Analytics</h1>
          <p>CRM, delivery and financial exports. Choose other dates and the general ledger in Finance → Reports.</p>
        </div>
      </div>
      <div className="dash-row">
        <Card title="CRM exports" badge={<Badge kind="live">Live</Badge>}>
          {list(crmExports)}
        </Card>
        <Card
          title="Delivery exports"
          badge={<Badge kind="live">Live</Badge>}
          action={
            <Link href="/admin/projects?view=report" className="textlink">
              Weekly report <ArrowRight size={14} />
            </Link>
          }
        >
          {list(deliveryExports)}
        </Card>
      </div>
      <Card
        title="Financial reports"
        sub="From posted journals · AED · open periods are provisional"
        badge={<Badge kind="live">Live</Badge>}
        action={
          <Link href="/admin/accounts?view=reports" className="textlink">
            Finance reports <ArrowRight size={14} />
          </Link>
        }
      >
        {list(financeExports)}
      </Card>
      <p className="card-note">
        Exports apply your current permissions on the server, are recorded in the
        audit log and neutralise spreadsheet formulas. Planned budgets are
        estimates, never revenue or expenses.
      </p>
      <Card title="Planned report families" badge={<Badge kind="planned">Planned</Badge>}>
        <ul className="plan-list">
          <li>Sales conversion and lead performance by cohort, owner and source</li>
          <li>Outstanding invoices and quotation conversion (Phase 5)</li>
          <li>PDF and XLSX outputs sharing filters and totals with the screen</li>
        </ul>
      </Card>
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
