import {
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
import { CompanySettings } from "../billing/CompanySettings";

/** What each later module will deliver. Nothing here is presented as working. */
const plans: Record<string, string[]> = {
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
          <p>Planned module · {n.phase}. Not available yet.</p>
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
      {user.founder && <CompanySettings />}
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
