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
import { TwoFactorCard } from "../auth/TwoFactorCard";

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
          Activate your account: replace the shared initial password below. Until you do, the rest of the workspace stays locked.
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
      {user.founder && !user.passwordInitial && <CompanySettings />}
      <div className="dash-row">
        <Card title="Active sessions">
          <Sessions csrf={user.csrf} />
        </Card>
        <Card title={user.passwordInitial ? "Activate your account" : "Change password"} badge={<Badge kind="live">Live</Badge>}>
          <PasswordCard csrf={user.csrf} initial={user.passwordInitial} />
        </Card>
      </div>
      <div className="dash-row">
        <Card title="Two-factor authentication" badge={<Badge kind="live">Live</Badge>}>
          {user.passwordInitial ? <p className="muted">Available after activation.</p> : <TwoFactorCard csrf={user.csrf} />}
        </Card>
        <Card title="Account security" badge={<Badge kind="live">Live</Badge>}>
          <ul className="plan-list icons">
            <li>
              <KeyRound size={16} aria-hidden /> Each founder activates an individual password (14+ characters). A
              custodian-issued, single-use code resets a forgotten one; any password change cancels outstanding codes.
            </li>
            <li>
              <ShieldCheck size={16} aria-hidden /> Two-factor authentication with any authenticator app, mandatory for
              the finance seat in production. Bank details, closes, reversals, voids and manual journals ask for your
              password again after 15 minutes.
            </li>
            <li>
              <LockKeyhole size={16} aria-hidden /> Backups are encrypted and verified, and a restore drill checks them.
            </li>
          </ul>
        </Card>
      </div>
    </div>
  );
}
