import { useState, type FormEvent } from "react";
import { LockKeyhole, Eye, EyeOff, Mail, KeyRound } from "lucide-react";
import { api } from "./data";
import { Button } from "./components/ui/button";
const logo = (name: string) => "/admin/brand/" + name + ".png";
const route = (name: string) => "/admin/" + name.toLowerCase();
export function Login() {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [show, setShow] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const fields = new FormData(e.currentTarget);
    try {
      const { csrf } = await api<{ csrf: string }>("auth/challenge");
      await api("auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(Object.fromEntries(fields)),
      });
      location.replace(route("Dashboard"));
    } catch (err) {
      setError((err as Error).message);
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
        <form onSubmit={submit}>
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
