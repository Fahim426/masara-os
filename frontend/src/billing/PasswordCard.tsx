import { useState } from "react";
import { CrmError } from "../crm/model";
import { Field } from "../finance/Forms";

/** Change the signed-in founder's own password (also first-use activation). The server signs out
 * every session, issues a fresh one for this browser and invalidates any outstanding recovery code. */
export function PasswordCard({ csrf, initial }: { csrf: string; initial?: boolean }) {
  const [v, setV] = useState({ current: "", next: "", again: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  async function save() {
    setError("");
    setDone(false);
    if (v.next !== v.again) return setError("The new passwords do not match.");
    if (v.next.length < 14) return setError("Use at least 14 characters.");
    setBusy(true);
    try {
      const r = await fetch("/api/erp/v1/me/password", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ current: v.current, password: v.next }),
      });
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new CrmError(typeof d.detail === "string" ? d.detail : Array.isArray(d.detail) ? "Use at least 14 characters." : "The password could not be changed.");
      }
      setV({ current: "", next: "", again: "" });
      setDone(true);
      // The session (and its request token) was replaced; reload to pick up the new one.
      setTimeout(() => location.reload(), 900);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <form className="form-grid" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <Field label={initial ? "Shared initial password" : "Current password"} required wide><input type="password" autoComplete="current-password" value={v.current} onChange={(e) => setV({ ...v, current: e.target.value })} required /></Field>
      <Field label="New password" required hint="At least 14 characters. Not your name, the company name or the initial password."><input type="password" autoComplete="new-password" value={v.next} onChange={(e) => setV({ ...v, next: e.target.value })} minLength={14} required /></Field>
      <Field label="Repeat new password" required><input type="password" autoComplete="new-password" value={v.again} onChange={(e) => setV({ ...v, again: e.target.value })} required /></Field>
      {error && <p className="form-error wide" role="alert">{error}</p>}
      {done && <p className="wide ok-text" role="status">Password changed. Your other sessions were signed out. Reloading…</p>}
      <div className="form-actions wide"><button className="btn primary" disabled={busy}>{busy ? "Saving…" : initial ? "Activate account" : "Change password"}</button></div>
    </form>
  );
}
