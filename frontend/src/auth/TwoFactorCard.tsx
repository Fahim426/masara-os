import { useEffect, useState } from "react";
import { Field } from "../finance/Forms";

type Status = { enabled: boolean; recovery_left: number; required: boolean };

async function call<T>(path: string, csrf: string, body?: unknown): Promise<T> {
  const r = await fetch("/api/erp/v1/me/mfa" + path, {
    method: body === undefined && path === "" ? "GET" : "POST",
    headers: { "X-CSRF-Token": csrf, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "The request could not be completed. Please retry.");
  return d as T;
}

/** Time-based one-time codes (any standard authenticator app). Enrolment, recovery codes and removal
 * each need a recent password confirmation; the server enforces it. */
export function TwoFactorCard({ csrf }: { csrf: string }) {
  const [status, setStatus] = useState<Status>();
  const [setup, setSetup] = useState<{ secret: string; uri: string }>();
  const [codes, setCodes] = useState<string[]>();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = () => call<Status>("", csrf).then(setStatus).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, [csrf]);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="form-grid">
      {status && (
        <p className="wide">
          {status.enabled
            ? `Two-factor authentication is on. ${status.recovery_left} unused recovery code(s) left.`
            : status.required
              ? "Two-factor authentication is required for the finance seat. Set it up now."
              : "Two-factor authentication is off. Turn it on to protect your account."}
        </p>
      )}
      {codes && (
        <div className="wide">
          <p><b>Save these recovery codes now.</b> Each works once if you lose your authenticator. They are not shown again.</p>
          <pre className="recovery-codes">{codes.join("\n")}</pre>
        </div>
      )}
      {setup && (
        <>
          <p className="wide muted">
            In your authenticator app choose “enter a setup key” and type this key (time-based, 6 digits), then enter the code it shows.
          </p>
          <Field label="Setup key" wide>
            <input readOnly value={setup.secret.replace(/(.{4})/g, "$1 ").trim()} onFocus={(e) => e.target.select()} />
          </Field>
          <Field label="Code from the app" required>
            <input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
          </Field>
        </>
      )}
      {error && <p className="form-error wide" role="alert">{error}</p>}
      <div className="form-actions wide">
        {status && !status.enabled && !setup && (
          <button className="btn primary" disabled={busy} onClick={() => run(async () => setSetup(await call("/setup", csrf, {})))}>
            Set up two-factor
          </button>
        )}
        {setup && (
          <button
            className="btn primary"
            disabled={busy || code.length !== 6}
            onClick={() =>
              run(async () => {
                const r = await call<{ recovery_codes: string[] }>("/enable", csrf, { code });
                setCodes(r.recovery_codes);
                setSetup(undefined);
                setCode("");
                await load();
              })
            }
          >
            Turn on
          </button>
        )}
        {status?.enabled && (
          <button className="btn" disabled={busy} onClick={() => run(async () => { setCodes((await call<{ recovery_codes: string[] }>("/recovery-codes", csrf, {})).recovery_codes); await load(); })}>
            New recovery codes
          </button>
        )}
        {status?.enabled && !status.required && (
          <button className="btn" disabled={busy} onClick={() => run(async () => { await call("/disable", csrf, {}); setCodes(undefined); await load(); })}>
            Turn off
          </button>
        )}
      </div>
    </div>
  );
}
