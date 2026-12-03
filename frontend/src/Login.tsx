import { useState, type FormEvent } from "react";
import { LockKeyhole, Eye, EyeOff, Mail, KeyRound } from "lucide-react";
import { api } from "./data";
import { Button } from "./components/ui/button";
const logo = (name: string) => "/admin/brand/" + name + ".png";
const route = (name: string) => "/admin/" + name.toLowerCase();
export function Login() {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [show, setShow] = useState(false),
    [second, setSecond] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const fields = new FormData(e.currentTarget);
    try {
      const { csrf } = await api<{ csrf: string }>("auth/challenge");
      const r = await api<{ ok: boolean; mfa?: boolean }>(second ? "auth/mfa" : "auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(Object.fromEntries(fields)),
      });
      if (r.mfa) {
        setSecond(true);
        setBusy(false);
        return;
      }
      location.replace(route("Dashboard"));
    } catch (err) {
      const message = (err as Error).message;
      setError(second && message.startsWith("Email or password") ? "The code is not valid, or the sign-in expired. Try again." : message);
      if (second && message.startsWith("Email or password")) setSecond(false);
      setBusy(false);
    }
  }
  return (
    <main className="login">
      <aside className="cover">
        <img src={logo("logo-primary-ivory")} alt="Masara AI" />
        <div>
          <p className="eyebrow">MASARA OS</p>
          <h1>
            Company
            <br />
            workspace
          </h1>
        </div>
        <small>Private workspace · Local edition</small>
      </aside>
      <section className="loginform">
        <img
          className="mobilebrand"
          src={logo(
            document.documentElement.dataset.theme === "dark"
              ? "logo-primary-ivory"
              : "logo-primary-forest",
          )}
          alt="Masara AI"
        />
        <div className="iconbox">
          <LockKeyhole />
        </div>
        <h2>Welcome back</h2>
        <p>Sign in with your Masara founder account.</p>
        {second ? (
        <form onSubmit={submit} key="mfa">
          <label>
            Authenticator code
            <div className="input">
              <KeyRound size={17} />
              <input name="code" autoComplete="one-time-code" inputMode="text" maxLength={20} required autoFocus placeholder="6-digit code or recovery code" />
            </div>
          </label>
          {error && <p role="alert">{error}</p>}
          <Button disabled={busy}>{busy ? "Checking…" : "Verify"}</Button>
        </form>
        ) : (
        <form onSubmit={submit} key="password">
          <label>
            Email address
            <div className="input">
              <Mail size={17} />
              <input
                name="email"
                type="email"
                autoComplete="username"
                required
                placeholder="you@masara.test"
              />
            </div>
          </label>
          <label>
            Password
            <div className="input">
              <KeyRound size={17} />
              <input
                name="password"
                type={show ? "text" : "password"}
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                aria-label={show ? "Hide password" : "Show password"}
                onClick={() => setShow(!show)}
              >
                {show ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </label>
          {error && <p role="alert">{error}</p>}
          <Button disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        </form>
        )}
        <small>Access is limited to invited accounts.</small>
        <p>
          <a className="resetlink" href="/admin/reset">
            Reset password
          </a>
        </p>
      </section>
    </main>
  );
}
