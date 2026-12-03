import {
  KeyRound,
  ShieldCheck,
  LockKeyhole,
  Sun,
  Moon,
} from "lucide-react";
import { role } from "../data";
import { useShell } from "../shell/Shell";
import { Badge, Card } from "../components/ui/states";
import { Sessions } from "../Sessions";
import { CompanySettings } from "../billing/CompanySettings";
import { PasswordCard } from "../billing/PasswordCard";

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
      {user.passwordInitial && (
        <p className="toast error" role="alert">
          You are still using the shared initial password. Change it below; every founder needs a unique password before production.
        </p>
      )}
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
        <Card title="Change password" badge={<Badge kind="live">Live</Badge>}>
          <PasswordCard />
        </Card>
      </div>
      <div className="dash-row">
        <Card title="Account security" badge={<Badge kind="warn">Partly live</Badge>}>
          <ul className="plan-list icons">
            <li>
              <KeyRound size={16} aria-hidden /> Passwords can be changed here, and a
              custodian-issued, single-use recovery code resets a forgotten one.
            </li>
            <li>
              <ShieldCheck size={16} aria-hidden /> Two-factor authentication: the
              session flow is ready for a challenge step before production.
            </li>
            <li>
              <LockKeyhole size={16} aria-hidden /> Encrypted backups and recovery drills
              are required before production.
            </li>
          </ul>
        </Card>
      </div>
    </div>
  );
}
