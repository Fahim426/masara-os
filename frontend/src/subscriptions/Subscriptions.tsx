import { useEffect, useRef, useState } from "react";
import { BellRing, Download, Plus, RefreshCw, Send } from "lucide-react";
import { useShell } from "../shell/Shell";
import { Link } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, type Row } from "../crm/model";
import { Modal } from "../projects/Forms";
import { aed, cleanAmount, fin, requestLink, validAmount, type Category } from "../finance/api";
import { Field, ProjectSelect } from "../finance/Forms";
import "../finance/finance.css";

export type Subscription = Row & {
  name: string;
  vendor: string;
  category_id: number;
  category: string;
  amount: string;
  cadence: "monthly" | "quarterly" | "semiannual" | "annual";
  renewal_date: string;
  auto_renew: boolean;
  status: "active" | "paused" | "cancelled";
  owner_id: number;
  owner: string;
  project_id: number | null;
  project: string | null;
  notes: string;
  days_left: number;
  monthly_estimate: string;
  payments: number;
  paid_total: string;
  last_paid: string | null;
  open_request: number | null;
  version: number;
};
type Listing = {
  items: Subscription[];
  estimated_monthly: string;
  estimated_annual: string;
  due_30: number;
  alerts: (Row & { name: string; days_left: number; notices: number[]; stage: string; renewal_date: string; amount: string })[];
};

const cadences: [Subscription["cadence"], string][] = [
  ["monthly", "Monthly"],
  ["quarterly", "Quarterly"],
  ["semiannual", "Every six months"],
  ["annual", "Annual"],
];

/** Renewal stage shown on each row: the tightest reminder window reached. */
export function renewalStage(days: number) {
  if (days < 0) return { label: "Expired", cls: "bad" };
  if (days <= 1) return { label: "Due within 1 day", cls: "bad" };
  if (days <= 7) return { label: "Due within 7 days", cls: "bad" };
  if (days <= 15) return { label: "Due within 15 days", cls: "warn" };
  if (days <= 30) return { label: "Due within 30 days", cls: "warn" };
  return { label: "Scheduled", cls: "" };
}

export function Subscriptions() {
  const { user, crm, refreshCrm } = useShell();
  const [data, setData] = useState<Listing>();
  const [error, setError] = useState("");
  const [tick, setTick] = useState(0);
  const [categories, setCategories] = useState<Category[]>([]);
  const [edit, setEdit] = useState<Subscription | "new">();
  const [pay, setPay] = useState<Subscription>();
  const [filter, setFilter] = useState<"active" | "due" | "all">("active");
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const seat = user.canWriteFinance;
  useEffect(() => {
    setError("");
    fin<Listing>("/subscriptions", user)
      .then(setData)
      .catch((e) => setError((e as Error).message));
  }, [user, tick]);
  useEffect(() => {
    fin<Category[]>("/categories", user).then(setCategories).catch(() => setCategories([]));
  }, [user]);
  const changed = (text: string) => {
    setMessage({ text });
    setTick((n) => n + 1);
    refreshCrm();
  };
  async function renew(s: Subscription) {
    try {
      const r = await fin<{ renewal_date: string }>(`/subscriptions/${s.id}/renew`, user, "POST", { version: s.version });
      changed(`${s.name} renewed. Next renewal ${dubaiDate(r.renewal_date)}. No expense was posted.`);
    } catch (e) {
      setMessage({ text: (e as Error).message, error: true });
    }
  }
  const items = (data?.items || []).filter((s) => (filter === "all" ? true : filter === "due" ? s.status === "active" && s.days_left <= 30 : s.status === "active"));
  return (
    <div className="page finance">
      <div className="page-head">
        <div>
          <h1>Subscriptions &amp; Renewals</h1>
          <p>Recurring tools and services, with reminders 30, 15, 7 and 1 day before each renewal. Costs here are estimates, not transactions.</p>
        </div>
        <div className="head-actions">
          <a className="btn ghost" href="/api/erp/v1/finance/subscriptions.csv" download>
            <Download size={16} aria-hidden /> CSV
          </a>
          {seat && (
            <button className="btn primary" onClick={() => setEdit("new")}>
              <Plus size={16} aria-hidden /> Subscription
            </button>
          )}
        </div>
      </div>
      {message && (
        <div className={"toast" + (message.error ? " error" : "")} role={message.error ? "alert" : "status"}>
          {message.text}
        </div>
      )}
      {error ? (
        <ErrorState message={error} retry={() => setTick((n) => n + 1)} />
      ) : (
        <>
          <section className="metric-grid" aria-label="Recurring cost estimates">
            {!data ? (
              [0, 1, 2].map((i) => <Skeleton key={i} className="kpi" />)
            ) : (
              <>
                <div className="kpi">
                  <span className="kpi-label">Estimated monthly</span>
                  <strong>AED {aed(data.estimated_monthly)}</strong>
                  <span className="kpi-sub">Active subscriptions, monthly equivalent</span>
                </div>
                <div className="kpi">
                  <span className="kpi-label">Estimated annual</span>
                  <strong>AED {aed(data.estimated_annual)}</strong>
                  <span className="kpi-sub">Not a liability until billed</span>
                </div>
                <div className={"kpi" + (data.due_30 ? " alert" : "")}>
                  <span className="kpi-label">Renewing in 30 days</span>
                  <strong>{data.due_30}</strong>
                  <span className="kpi-sub">Including any already expired</span>
                </div>
              </>
            )}
          </section>
          {data && data.alerts.length > 0 && (
            <Card title="Renewal reminders" sub="Raised once per reminder window and shown in the notification bell" badge={<Badge kind="live">Live</Badge>}>
              <ul className="agenda">
                {data.alerts.map((a) => (
                  <li key={a.id}>
                    <span className={"date-chip" + (a.days_left <= 7 ? " late" : "")}>{a.days_left < 0 ? "Expired" : a.days_left + " d"}</span>
                    <span>
                      <b>
                        <BellRing size={14} aria-hidden /> {a.name}
                      </b>
                      <small>
                        Renews {dubaiDate(a.renewal_date)} · est. AED {aed(a.amount)} · {a.stage}
                        {a.notices.length ? " · notices sent: " + a.notices.map((n) => n + "-day").join(", ") : ""}
                      </small>
                    </span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <div className="toolbar">
            <span className="seg" role="group" aria-label="Subscription filter">
              {(
                [
                  ["active", "Active"],
                  ["due", "Due in 30 days"],
                  ["all", "All"],
                ] as const
              ).map(([k, l]) => (
                <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}>
                  {l}
                </button>
              ))}
            </span>
          </div>
          <Card title="Subscriptions" sub={data ? `${items.length} shown` : ""} badge={<Badge kind="live">Live</Badge>} className="flush">
            {!data ? (
              <Skeleton className="list" />
            ) : !items.length ? (
              <Empty
                title="No subscriptions here"
                text={seat ? "Add the tools and services the company renews, so renewals are never missed." : "The finance founder records subscriptions. You can request payment for any renewal."}
                action={seat ? <button className="btn" onClick={() => setEdit("new")}>Add subscription</button> : undefined}
              />
            ) : (
              <div className="table-scroll">
                <table className="data">
                  <thead>
                    <tr>
                      <th>Subscription</th>
                      <th>Next renewal</th>
                      <th className="num">Est. per cycle</th>
                      <th className="num hide-sm">Monthly</th>
                      <th className="hide-sm">Owner</th>
                      <th className="hide-sm">Expensed to date</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((s) => {
                      const stage = renewalStage(s.days_left);
                      return (
                        <tr key={s.id} className={s.status === "active" ? "" : "inactive"}>
                          <td>
                            {seat ? (
                              <button className="rowlink linkish" onClick={() => setEdit(s)}>
                                {s.name}
                              </button>
                            ) : (
                              <b>{s.name}</b>
                            )}
                            <small className="muted block-sm">
                              {[s.vendor, s.category, cadences.find((c) => c[0] === s.cadence)?.[1], s.auto_renew ? "auto-renews" : "", s.project].filter(Boolean).join(" · ")}
                            </small>
                          </td>
                          <td>
                            {dubaiDate(s.renewal_date)}
                            {s.status === "active" ? (
                              stage.cls && <span className={"status " + stage.cls}>{stage.label}</span>
                            ) : (
                              <span className="status">{s.status === "paused" ? "Paused" : "Cancelled"}</span>
                            )}
                          </td>
                          <td className="num">{aed(s.amount)}</td>
                          <td className="num hide-sm">{aed(s.monthly_estimate)}</td>
                          <td className="hide-sm">{s.owner}</td>
                          <td className="hide-sm">
                            AED {aed(s.paid_total)}
                            {s.last_paid && <small className="muted block-sm">last expense {dubaiDate(s.last_paid)}</small>}
                          </td>
                          <td className="row-actions">
                            {s.status === "active" &&
                              (s.open_request ? (
                                <Link className="btn ghost small" href={requestLink(s.open_request)}>
                                  Request open
                                </Link>
                              ) : (
                                <button className="btn ghost small" onClick={() => setPay(s)}>
                                  <Send size={14} aria-hidden /> Request payment
                                </button>
                              ))}
                            {seat && s.status === "active" && (
                              <button className="btn ghost small" onClick={() => renew(s)} title="Advance the renewal date one cycle. Posts nothing.">
                                <RefreshCw size={14} aria-hidden /> Renewed
                              </button>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
          <p className="muted small">
            Paying a renewal is an expense recorded by the finance founder, usually from a payment request. Marking a subscription renewed only moves its date.
          </p>
        </>
      )}
      {edit && (
        <SubscriptionForm
          existing={edit === "new" ? undefined : edit}
          categories={categories}
          founders={crm?.founders || [{ id: user.id, name: user.name }]}
          onClose={() => setEdit(undefined)}
          onSaved={(text) => {
            setEdit(undefined);
            changed(text);
          }}
        />
      )}
      {pay && (
        <PaymentRequest
          sub={pay}
          onClose={() => setPay(undefined)}
          onSaved={() => {
            setPay(undefined);
            changed("Payment request sent to finance.");
          }}
        />
      )}
    </div>
  );
}

function SubscriptionForm({
  existing,
  categories,
  founders,
  onClose,
  onSaved,
}: {
  existing?: Subscription;
  categories: Category[];
  founders: { id: number; name: string }[];
  onClose: () => void;
  onSaved: (text: string) => void;
}) {
  const { user } = useShell();
  const [v, setV] = useState<Record<string, string>>({
    name: existing?.name || "",
    vendor: existing?.vendor || "",
    category_id: existing ? String(existing.category_id) : String(categories.find((c) => c.code === "SUBS")?.id || ""),
    amount: existing?.amount || "",
    cadence: existing?.cadence || "monthly",
    renewal_date: existing?.renewal_date || dubaiToday(),
    auto_renew: existing?.auto_renew ? "1" : "",
    owner_id: String(existing?.owner_id || user.id),
    project_id: existing?.project_id ? String(existing.project_id) : "",
    notes: existing?.notes || "",
    status: existing?.status || "active",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  // Categories may arrive after the form opens; default new subscriptions to software subscriptions.
  useEffect(() => {
    if (existing) return;
    const subs = categories.find((c) => c.code === "SUBS");
    if (subs) setV((x) => (x.category_id ? x : { ...x, category_id: String(subs.id) }));
  }, [categories, existing]);
  async function save() {
    setError("");
    if (!validAmount(v.amount)) return setError("Enter the estimated AED cost per cycle.");
    if (!v.category_id) return setError("Choose a category.");
    const body = {
      name: v.name,
      vendor: v.vendor,
      category_id: Number(v.category_id),
      amount: cleanAmount(v.amount),
      cadence: v.cadence,
      renewal_date: v.renewal_date,
      auto_renew: !!v.auto_renew,
      owner_id: Number(v.owner_id),
      project_id: v.project_id ? Number(v.project_id) : null,
      notes: v.notes,
    };
    setBusy(true);
    try {
      if (existing) {
        await fin("/subscriptions/" + existing.id, user, "PATCH", { ...body, status: v.status, version: existing.version });
        onSaved("Subscription updated.");
      } else {
        await fin("/subscriptions", user, "POST", body, key.current);
        onSaved("Subscription added.");
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={existing ? "Edit subscription" : "New subscription"} onClose={onClose} busy={busy}>
      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <Field label="Name" required>
          <input value={v.name} onChange={(e) => set("name", e.target.value)} minLength={2} maxLength={160} required />
        </Field>
        <Field label="Vendor">
          <input value={v.vendor} onChange={(e) => set("vendor", e.target.value)} maxLength={160} />
        </Field>
        <Field label="Estimated cost per cycle (AED)" required hint="An estimate for planning. It is not posted.">
          <input inputMode="decimal" placeholder="0.00" value={v.amount} onChange={(e) => set("amount", e.target.value)} required />
        </Field>
        <Field label="Billing cycle" required>
          <select value={v.cadence} onChange={(e) => set("cadence", e.target.value)}>
            {cadences.map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Next renewal date" required>
          <input type="date" value={v.renewal_date} onChange={(e) => set("renewal_date", e.target.value)} required />
        </Field>
        <Field label="Expense category" required>
          <select value={v.category_id} onChange={(e) => set("category_id", e.target.value)} required>
            <option value="">Choose…</option>
            {categories
              .filter((c) => c.active)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </select>
        </Field>
        <Field label="Owner" required>
          <select value={v.owner_id} onChange={(e) => set("owner_id", e.target.value)}>
            {founders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Project">
          <ProjectSelect value={v.project_id} onChange={(x) => set("project_id", x)} />
        </Field>
        {existing && (
          <Field label="Status">
            <select value={v.status} onChange={(e) => set("status", e.target.value)}>
              <option value="active">Active</option>
              <option value="paused">Paused</option>
              <option value="cancelled">Cancelled</option>
            </select>
          </Field>
        )}
        <label className="check wide">
          <input type="checkbox" checked={!!v.auto_renew} onChange={(e) => set("auto_renew", e.target.checked ? "1" : "")} /> Renews automatically with the vendor
        </label>
        <Field label="Notes" wide>
          <textarea rows={2} value={v.notes} onChange={(e) => set("notes", e.target.value)} maxLength={1000} />
        </Field>
        {error && (
          <p className="form-error wide" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="btn primary" disabled={busy}>
            {busy ? "Saving…" : "Save"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function PaymentRequest({ sub, onClose, onSaved }: { sub: Subscription; onClose: () => void; onSaved: () => void }) {
  const { user } = useShell();
  const [amount, setAmount] = useState(sub.amount);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  async function save() {
    if (!validAmount(amount)) return setError("Enter a positive AED amount.");
    setBusy(true);
    setError("");
    try {
      await fin(`/subscriptions/${sub.id}/request-payment`, user, "POST", { amount: cleanAmount(amount), note }, key.current);
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={"Request payment · " + sub.name} onClose={onClose} busy={busy}>
      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <p className="wide muted">
          Sends a submitted expense request to the finance founder for the renewal due {dubaiDate(sub.renewal_date)}. Nothing is posted until finance approves and records it.
        </p>
        <Field label="Amount (AED)" required>
          <input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required />
        </Field>
        <Field label="Note" wide>
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
        </Field>
        {error && (
          <p className="form-error wide" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="btn primary" disabled={busy}>
            {busy ? "Sending…" : "Send to finance"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
