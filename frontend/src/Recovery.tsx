import { useState, type FormEvent } from "react";
import { api } from "./data";
import { Button } from "./components/ui/button";
export function Recovery() {
  const [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    const fields = new FormData(e.currentTarget);
    try {
      const { csrf } = await api<{ csrf: string }>("auth/challenge");
      await api("auth/password-reset/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(Object.fromEntries(fields)),
      });
      location.replace("/admin/login");
    } catch {
      setStatus(
        "Unsuccessful. Check the code (it works once, for 20 minutes) and use a password of at least 14 characters that avoids your name and the company name.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <aside className="cover">
        <img src="/admin/brand/logo-primary-ivory.png" alt="Masara AI" />
        <h1>
          Account
          <br />
          recovery
        </h1>
      </aside>
      <section className="loginform">
        <h2>Activate or reset</h2>
        <p>Use the one-time activation or recovery code provided by your workspace custodian.</p>
        <form onSubmit={submit}>
          <label>
            Activation or recovery code
            <input
              className="input"
              type="password"
              name="token"
              required
              autoComplete="one-time-code"
            />
          </label>
          <label>
            New password
            <input
              className="input"
              type="password"
              name="password"
              minLength={14}
              maxLength={256}
              required
              autoComplete="new-password"
            />
          </label>
          <Button disabled={busy}>Set password</Button>
          <p role="status">{status}</p>
        </form>
        <a href="/admin/login">Return to sign in</a>
      </section>
    </main>
  );
}
