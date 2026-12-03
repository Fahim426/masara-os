import { useEffect, useState, type FormEvent } from "react";
import { Modal } from "../projects/Forms";
import { Field } from "../finance/Forms";

/**
 * Account-state guard. The server marks responses with `X-Account-State`:
 * - `reauth`: a sensitive action needs a recent password (and two-factor code). The founder confirms
 *   in a dialog and the original request is sent once more, unchanged.
 * - `activation`: the account still uses the shared initial password; the app opens the activation page,
 *   where the founder redeems their individual custodian code.
 * The browser never decides authority: these are prompts, and the server re-checks every request.
 */
type Waiter = (ok: boolean) => void;
let ask: ((w: Waiter) => void) | undefined;
let csrf = "";

export function setGuardCsrf(value: string) {
  csrf = value;
}

export function installGuard() {
  const original = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const response = await original(input, init);
    const state = response.headers.get("X-Account-State");
    if (response.status === 403 && state === "activation" && !["/admin/reset", "/admin/login"].includes(location.pathname)) {
      location.assign("/admin/reset");
    }
    if (response.status === 403 && state === "reauth" && ask) {
      const confirmed = await new Promise<boolean>((resolve) => ask!(resolve));
      if (confirmed) return original(input, init);
    }
    return response;
  };
}

export function ReauthHost() {
  const [waiter, setWaiter] = useState<Waiter>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    ask = (w) => setWaiter(() => w);
    return () => {
      ask = undefined;
    };
  }, []);
  if (!waiter) return null;
  const finish = (ok: boolean) => {
    waiter(ok);
    setWaiter(undefined);
    setError("");
  };
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    try {
      const r = await fetch("/api/erp/v1/auth/reauth", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ password: fields.password, code: fields.code || "" }),
      });
      if (!r.ok) throw new Error(r.status === 429 ? "Too many attempts. Try again in ten minutes." : "The password or code is not correct.");
      finish(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Confirm it's you" onClose={() => finish(false)} busy={busy}>
      <form className="form-grid" onSubmit={submit}>
        <p className="wide muted">Sensitive actions need a recent sign-in. Confirm your password to continue.</p>
        <Field label="Password" required wide>
          <input name="password" type="password" autoComplete="current-password" required autoFocus />
        </Field>
        <Field label="Authenticator or recovery code" hint="Only if two-factor authentication is on." wide>
          <input name="code" autoComplete="one-time-code" maxLength={20} />
        </Field>
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn" onClick={() => finish(false)} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy}>{busy ? "Checking…" : "Confirm"}</button>
        </div>
      </form>
    </Modal>
  );
}
