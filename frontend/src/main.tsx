import { useEffect, useState, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { Login } from "./Login";
import { Recovery } from "./Recovery";
import { api, currentNav, type User } from "./data";
import { Shell } from "./shell/Shell";
import { useLocation } from "./shell/router";
import { SettingsPage } from "./pages/Modules";
import { Skeleton } from "./components/ui/states";
import { installGuard, ReauthHost, setGuardCsrf } from "./auth/Guard";
import "./style.css";
import "./app.css";
import "./crm/crm.css";

const Dashboard = lazy(() =>
  import("./dashboard/Dashboard").then((m) => ({ default: m.Dashboard })),
);
const CrmWorkspace = lazy(() =>
  import("./crm/CrmWorkspace").then((m) => ({ default: m.CrmWorkspace })),
);
const ProjectsWorkspace = lazy(() =>
  import("./projects/ProjectsWorkspace").then((m) => ({ default: m.ProjectsWorkspace })),
);
const FinanceWorkspace = lazy(() =>
  import("./finance/FinanceWorkspace").then((m) => ({ default: m.FinanceWorkspace })),
);
const Subscriptions = lazy(() =>
  import("./subscriptions/Subscriptions").then((m) => ({ default: m.Subscriptions })),
);
const Billing = lazy(() => import("./billing/Billing").then((m) => ({ default: m.Billing })));
const Documents = lazy(() => import("./documents/Documents").then((m) => ({ default: m.Documents })));
const Reports = lazy(() => import("./reports/Reports").then((m) => ({ default: m.Reports })));
const MyWorkspace = lazy(() =>
  import("./workspace/MyWorkspace").then((m) => ({ default: m.MyWorkspace })),
);

function Page() {
  const path = useLocation();
  const n = currentNav(path.split("?")[0]);
  useEffect(() => {
    document.title = n.label + " · Masara OS";
  }, [n.label]);
  const page =
    n.key === "dashboard" ? (
      <Dashboard />
    ) : n.key === "crm" ? (
      <CrmWorkspace />
    ) : n.key === "projects" ? (
      <ProjectsWorkspace />
    ) : n.key === "accounts" ? (
      <FinanceWorkspace />
    ) : n.key === "subscriptions" ? (
      <Subscriptions />
    ) : n.key === "workspace" ? (
      <MyWorkspace />
    ) : n.key === "quotations" ? (
      <Billing kind="quotation" />
    ) : n.key === "invoices" ? (
      <Billing kind="invoice" />
    ) : n.key === "reports" ? (
      <Reports />
    ) : n.key === "documents" ? (
      <Documents />
    ) : n.key === "settings" ? (
      <SettingsPage />
    ) : (
      <Documents />
    );
  return (
    <Suspense fallback={<Skeleton className="page-skeleton" />}>{page}</Suspense>
  );
}

function App() {
  const [user, setUser] = useState<User>();
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    api<User>("me")
      .then((u) => {
        setGuardCsrf(u.csrf);
        // First use: nothing but activation until the shared initial password is replaced.
        if (u.passwordInitial && location.pathname !== "/admin/settings") location.replace("/admin/settings");
        else setUser(u);
      })
      .catch((e) => setError((e as Error).message));
  }, [retry]);
  if (!user)
    return (
      <main className="loading" role="status">
        {error ? (
          <>
            <p>{error}</p>
            <button
              className="button"
              onClick={() => {
                setError("");
                setRetry(retry + 1);
              }}
            >
              Retry
            </button>
          </>
        ) : (
          "Loading workspace…"
        )}
      </main>
    );
  return (
    <>
      <Shell user={user}>
        <Page />
      </Shell>
      <ReauthHost />
    </>
  );
}

installGuard();
document.documentElement.dataset.theme =
  localStorage.getItem("masara-theme") === "dark" ? "dark" : "light";
createRoot(document.getElementById("root")!).render(
  location.pathname === "/admin/login" ? (
    <Login />
  ) : location.pathname === "/admin/reset" ? (
    <Recovery />
  ) : (
    <App />
  ),
);
