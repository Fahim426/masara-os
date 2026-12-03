import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { User } from "../data";
import { dubaiToday, request, type Row } from "../crm/model";
import { call } from "../projects/api";
import { Modal } from "../projects/Forms";
import {
  aed,
  cleanAmount,
  fin,
  validAmount,
  type Account,
  type Category,
  type Counterparty,
  type ExpenseRequest,
  type FinanceEvent,
  type OpenItem,
} from "./api";

export function Field({ label, required, hint, wide, children }: { label: string; required?: boolean; hint?: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className={"field" + (wide ? " wide" : "")}>
      <label className="field-contents">
        <span className={"field-label" + (required ? " required" : "")}>{label}</span>
        {children}
      </label>
      {hint && <small className="field-hint">{hint}</small>}
    </div>
  );
}

export type TxKind = "income" | "expense" | "receipt" | "payment" | "transfer" | "journal" | "opening" | "advance";
export const txTitles: Record<TxKind, string> = {
  income: "Record income",
  expense: "Record expense",
  receipt: "Record customer receipt",
  payment: "Record supplier payment",
  transfer: "Transfer between accounts",
  journal: "Manual journal",
  opening: "Opening balances",
  advance: "Recognize customer advance",
};
const txPath: Record<TxKind, string> = {
  income: "/transactions/income",
  expense: "/transactions/expense",
  receipt: "/transactions/receipt",
  payment: "/transactions/payment",
  transfer: "/transactions/transfer",
  journal: "/transactions/journal",
  opening: "/transactions/opening",
  advance: "/transactions/advance-recognition",
};

export function useProjects(user: User) {
  const [projects, setProjects] = useState<Row[]>([]);
  useEffect(() => {
    call<{ items: Row[] }>("?size=100", user)
      .then((r) => setProjects(r.items))
      .catch(() => setProjects([]));
  }, [user]);
  return projects;
}

export function ProjectSelect({ value, onChange, projects }: { value: string; onChange: (v: string) => void; projects: Row[] }) {
  return (
    <Field label="Project" hint="Tag project income and costs for profitability.">
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">No project (company)</option>
        {projects.map((p) => (
          <option key={p.id} value={p.id}>
            {String(p.name)} · {String(p.client_name)}
          </option>
        ))}
      </select>
    </Field>
  );
}

function CashSelect({ label = "Cash or bank account", value, onChange, accounts, required = true }: { label?: string; value: string; onChange: (v: string) => void; accounts: Account[]; required?: boolean }) {
  return (
    <Field label={label} required={required}>
      <select value={value} onChange={(e) => onChange(e.target.value)} required={required}>
        <option value="">Choose account</option>
        {accounts
          .filter((a) => (a.control === "cash" || a.control === "bank") && a.active)
          .map((a) => (
            <option key={a.id} value={a.id}>
              {a.code} {a.name} · AED {aed(a.balance)}
            </option>
          ))}
      </select>
    </Field>
  );
}

const num = (v: string) => (v ? Number(v) : null);

/** Default to the first active bank account once the chart has loaded (it may arrive after the form opens). */
function useDefaultBank(accounts: Account[], value: string, set: (v: string) => void) {
  useEffect(() => {
    if (value) return;
    const bank = accounts.find((a) => a.control === "bank" && a.active);
    if (bank) set(String(bank.id));
  }, [accounts]);
}

type Line = { account_id: string; side: "debit" | "credit"; amount: string; project_id: string; counterparty_id: string; memo: string };
const blankLine = (side: "debit" | "credit"): Line => ({ account_id: "", side, amount: "", project_id: "", counterparty_id: "", memo: "" });

/** One form for every posting type. Totals are checked here and again by the server and database. */
export function TransactionForm({
  kind,
  user,
  accounts,
  categories,
  preset = {},
  onClose,
  onSaved,
}: {
  kind: TxKind;
  user: User;
  accounts: Account[];
  categories: Category[];
  preset?: Record<string, string>;
  onClose: () => void;
  onSaved: (r: { id: number; number: string }) => void;
}) {
  const [v, setV] = useState<Record<string, string>>(() => ({
    date: dubaiToday(),
    amount: "",
    description: "",
    reference: "",
    treatment: kind === "income" ? "received" : "paid",
    cash_account_id: String(accounts.find((a) => a.control === "bank" && a.active)?.id ?? ""),
    to_account_id: "",
    due_date: "",
    client_id: "",
    counterparty_id: "",
    category_id: "",
    supplier: "",
    project_id: "",
    prepaid: "",
    prepaid_months: "12",
    prepaid_start: dubaiToday().slice(0, 7),
    evidence_note: "",
    ...preset,
  }));
  const [lines, setLines] = useState<Line[]>([blankLine("debit"), blankLine("credit")]);
  const [clients, setClients] = useState<Row[]>([]);
  const [parties, setParties] = useState<Counterparty[]>([]);
  const [items, setItems] = useState<OpenItem[]>([]);
  const [alloc, setAlloc] = useState<Record<number, string>>({});
  const [advances, setAdvances] = useState<{ counterparty_id: number; name: string; balance: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const projects = useProjects(user);
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  const cat = categories.find((c) => String(c.id) === v.category_id);
  useDefaultBank(accounts, v.cash_account_id, (x) => set("cash_account_id", x));

  useEffect(() => {
    if (kind === "income")
      request<{ items: Row[] }>("clients?size=100", user)
        .then((r) => setClients(r.items))
        .catch(() => setClients([]));
    if (kind === "receipt" || kind === "opening" || kind === "income")
      fin<Counterparty[]>("/counterparties?kind=customer", user).then((r) => setParties((p) => [...p.filter((x) => x.kind !== "customer"), ...r])).catch(() => undefined);
    if (kind === "payment" || kind === "opening")
      Promise.all([fin<Counterparty[]>("/counterparties?kind=supplier", user), fin<Counterparty[]>("/counterparties?kind=claimant", user)])
        .then(([a, b]) => setParties((p) => [...p.filter((x) => x.kind === "customer"), ...a, ...b]))
        .catch(() => undefined);
    if (kind === "advance") fin<typeof advances>("/advances", user).then(setAdvances).catch(() => setAdvances([]));
  }, [kind, user]);

  useEffect(() => {
    if ((kind !== "receipt" && kind !== "payment") || !v.counterparty_id) return setItems([]);
    const control = kind === "receipt" ? "receivable" : "payable";
    fin<OpenItem[]>(`/open-items?control=${control}&counterparty_id=${v.counterparty_id}`, user)
      .then((found) => {
        const owed = found.filter((i) => i.side === (kind === "receipt" ? "debit" : "credit"));
        setItems(owed);
        setAlloc({});
      })
      .catch(() => setItems([]));
  }, [kind, v.counterparty_id, user]);

  // Fill allocations oldest-first up to the amount received or paid.
  function autoAllocate() {
    let left = Number(cleanAmount(v.amount) || 0);
    const next: Record<number, string> = {};
    for (const i of items) {
      if (left <= 0) break;
      const take = Math.min(left, Number(i.residual));
      next[i.id] = take.toFixed(2);
      left = Math.round((left - take) * 100) / 100;
    }
    setAlloc(next);
  }

  const totals = useMemo(() => {
    const d = lines.filter((l) => l.side === "debit").reduce((s, l) => s + Number(cleanAmount(l.amount) || 0), 0);
    const c = lines.filter((l) => l.side === "credit").reduce((s, l) => s + Number(cleanAmount(l.amount) || 0), 0);
    return { d: Math.round(d * 100) / 100, c: Math.round(c * 100) / 100 };
  }, [lines]);
  const allocated = Object.values(alloc).reduce((s, x) => s + Number(x || 0), 0);

  async function save(e: FormEvent) {
    e.preventDefault();
    setError("");
    const multi = kind === "journal" || kind === "opening";
    if (!multi && !validAmount(v.amount)) return setError("Enter a positive AED amount with up to two decimals.");
    if (multi && (totals.d !== totals.c || totals.d === 0)) return setError("Debits and credits must be equal and above zero.");
    let body: Record<string, unknown> = { date: v.date };
    const base = { amount: cleanAmount(v.amount), reference: v.reference };
    if (kind === "income")
      body = {
        ...body,
        ...base,
        description: v.description,
        treatment: v.treatment,
        client_id: num(v.client_id),
        project_id: num(v.project_id),
        cash_account_id: v.treatment === "receivable" ? null : num(v.cash_account_id),
        due_date: v.treatment === "receivable" ? v.due_date || null : null,
      };
    else if (kind === "expense")
      body = {
        ...body,
        ...base,
        description: v.description,
        category_id: num(v.category_id),
        supplier: v.supplier,
        project_id: num(v.project_id),
        treatment: v.treatment,
        cash_account_id: v.treatment === "paid" ? num(v.cash_account_id) : null,
        due_date: v.treatment === "payable" ? v.due_date || null : null,
        prepaid_months: v.prepaid ? Number(v.prepaid_months) : null,
        prepaid_start: v.prepaid ? v.prepaid_start + "-01" : null,
        evidence_note: v.evidence_note,
      };
    else if (kind === "receipt" || kind === "payment")
      body = {
        ...body,
        ...base,
        description: v.description,
        cash_account_id: num(v.cash_account_id),
        counterparty_id: num(v.counterparty_id),
        allocations: Object.entries(alloc)
          .filter(([, a]) => Number(a) > 0)
          .map(([line_id, amount]) => ({ line_id: Number(line_id), amount: cleanAmount(amount) })),
      };
    else if (kind === "transfer")
      body = { ...body, ...base, description: v.description, from_account_id: num(v.cash_account_id), to_account_id: num(v.to_account_id) };
    else if (kind === "advance")
      body = { ...body, amount: cleanAmount(v.amount), counterparty_id: num(v.counterparty_id), project_id: num(v.project_id), description: v.description };
    else
      body = {
        ...body,
        description: v.description,
        reference: v.reference,
        lines: lines.map((l) => ({
          account_id: num(l.account_id),
          side: l.side,
          amount: cleanAmount(l.amount),
          project_id: num(l.project_id),
          counterparty_id: num(l.counterparty_id),
          memo: l.memo,
        })),
      };
    setBusy(true);
    try {
      const r = await fin<{ id: number; number: string }>(txPath[kind], user, "POST", body, key.current);
      onSaved(r);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const postable = accounts.filter((a) => a.active && (kind === "opening" ? a.kind !== "income" && a.kind !== "expense" : !["receivable", "payable", "advance", "tax", "prepaid"].includes(a.control)));
  const income = accounts.filter((a) => a.kind === "income" && a.active);

  return (
    <Modal title={txTitles[kind]} onClose={onClose} busy={busy} wide={kind === "journal" || kind === "opening" || kind === "receipt" || kind === "payment"}>
      <form className="form-grid" onSubmit={save} noValidate>
        <Field label="Date" required hint="Business date in Dubai. Future dates and closed periods are refused.">
          <input type="date" value={v.date} max={dubaiToday()} onChange={(e) => set("date", e.target.value)} required />
        </Field>
        {kind !== "journal" && kind !== "opening" && (
          <Field label="Amount (AED)" required>
            <input inputMode="decimal" placeholder="0.00" value={v.amount} onChange={(e) => set("amount", e.target.value)} required />
          </Field>
        )}
        {kind === "income" && (
          <>
            <Field label="Treatment" required hint="Received: cash in now. Receivable: the customer owes it. Advance: paid before the work is earned (a liability).">
              <select value={v.treatment} onChange={(e) => set("treatment", e.target.value)}>
                <option value="received">Received now</option>
                <option value="receivable">Receivable (customer owes)</option>
                <option value="advance">Advance received (not yet earned)</option>
              </select>
            </Field>
            <Field label="Customer (CRM client)" required={v.treatment !== "received"}>
              <select value={v.client_id} onChange={(e) => set("client_id", e.target.value)}>
                <option value="">{v.treatment === "received" ? "No customer" : "Choose client"}</option>
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>
                    {String(c.name)}
                  </option>
                ))}
              </select>
            </Field>
            {v.treatment === "receivable" ? (
              <Field label="Due date">
                <input type="date" value={v.due_date} onChange={(e) => set("due_date", e.target.value)} />
              </Field>
            ) : (
              <CashSelect label="Received into" value={v.cash_account_id} onChange={(x) => set("cash_account_id", x)} accounts={accounts} />
            )}
            <ProjectSelect value={v.project_id} onChange={(x) => set("project_id", x)} projects={projects} />
            {income.length > 1 && (
              <Field label="Income account">
                <select value={v.account_id || ""} onChange={(e) => set("account_id", e.target.value)}>
                  <option value="">4000 Services revenue</option>
                  {income
                    .filter((a) => a.code !== "4000")
                    .map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.code} {a.name}
                      </option>
                    ))}
                </select>
              </Field>
            )}
          </>
        )}
        {kind === "expense" && (
          <>
            <Field label="Category" required hint={cat?.misc ? "Miscellaneous: describe it clearly and give a receipt reference or an exception note." : undefined}>
              <select value={v.category_id} onChange={(e) => set("category_id", e.target.value)} required>
                <option value="">Choose category</option>
                {categories
                  .filter((c) => c.active)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} · {c.account_code}
                    </option>
                  ))}
              </select>
            </Field>
            <Field label="Supplier">
              <input value={v.supplier} onChange={(e) => set("supplier", e.target.value)} placeholder="e.g. Cloudway" />
            </Field>
            <Field label="Payment" required hint="Paid: money already left an account. Payable: a supplier bill to pay later.">
              <select value={v.treatment} onChange={(e) => set("treatment", e.target.value)}>
                <option value="paid">Paid now</option>
                <option value="payable">Payable (supplier bill)</option>
              </select>
            </Field>
            {v.treatment === "paid" ? (
              <CashSelect label="Paid from" value={v.cash_account_id} onChange={(x) => set("cash_account_id", x)} accounts={accounts} />
            ) : (
              <Field label="Due date">
                <input type="date" value={v.due_date} onChange={(e) => set("due_date", e.target.value)} />
              </Field>
            )}
            <ProjectSelect value={v.project_id} onChange={(x) => set("project_id", x)} projects={projects} />
            <Field label="Prepaid" hint="Spread a payment that covers future months, e.g. an annual licence.">
              <select value={v.prepaid} onChange={(e) => set("prepaid", e.target.value)}>
                <option value="">Expense now</option>
                <option value="yes">Prepaid · recognize monthly</option>
              </select>
            </Field>
            {v.prepaid && (
              <>
                <Field label="Months covered" required>
                  <input type="number" min={2} max={60} value={v.prepaid_months} onChange={(e) => set("prepaid_months", e.target.value)} />
                </Field>
                <Field label="First month" required>
                  <input type="month" value={v.prepaid_start} onChange={(e) => set("prepaid_start", e.target.value)} />
                </Field>
              </>
            )}
            {cat?.misc && (
              <Field label="Receipt or exception note" wide hint="Required for miscellaneous expenses when there is no supplier reference.">
                <input value={v.evidence_note} onChange={(e) => set("evidence_note", e.target.value)} />
              </Field>
            )}
          </>
        )}
        {(kind === "receipt" || kind === "payment") && (
          <>
            <Field label={kind === "receipt" ? "Customer" : "Supplier or founder"} required>
              <select value={v.counterparty_id} onChange={(e) => set("counterparty_id", e.target.value)} required>
                <option value="">Choose</option>
                {parties
                  .filter((p) => (kind === "receipt" ? p.kind === "customer" : p.kind !== "customer"))
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                      {p.kind === "claimant" ? " · reimbursement" : ""}
                    </option>
                  ))}
              </select>
            </Field>
            <CashSelect label={kind === "receipt" ? "Received into" : "Paid from"} value={v.cash_account_id} onChange={(x) => set("cash_account_id", x)} accounts={accounts} />
          </>
        )}
        {kind === "transfer" && (
          <>
            <CashSelect label="From" value={v.cash_account_id} onChange={(x) => set("cash_account_id", x)} accounts={accounts} />
            <CashSelect label="To" value={v.to_account_id} onChange={(x) => set("to_account_id", x)} accounts={accounts} />
          </>
        )}
        {kind === "advance" && (
          <>
            <Field label="Customer advance" required hint="Moves earned work from the advance liability to revenue.">
              <select value={v.counterparty_id} onChange={(e) => set("counterparty_id", e.target.value)} required>
                <option value="">Choose customer</option>
                {advances.map((a) => (
                  <option key={a.counterparty_id} value={a.counterparty_id}>
                    {a.name} · AED {aed(a.balance)} unearned
                  </option>
                ))}
              </select>
            </Field>
            <ProjectSelect value={v.project_id} onChange={(x) => set("project_id", x)} projects={projects} />
          </>
        )}
        <Field label={kind === "journal" || kind === "opening" ? "Reason" : "Description"} required={kind !== "receipt" && kind !== "payment" && kind !== "transfer" && kind !== "advance"} wide>
          <input value={v.description} onChange={(e) => set("description", e.target.value)} placeholder={kind === "journal" ? "Why this adjustment is needed" : ""} />
        </Field>
        {kind !== "advance" && (
          <Field
            label="Reference"
            required={kind === "receipt" || kind === "payment"}
            hint={kind === "receipt" || kind === "payment" ? "Bank transaction reference. A reference can be recorded once per account." : "Supplier bill or receipt number. Prevents duplicates."}
          >
            <input value={v.reference} onChange={(e) => set("reference", e.target.value)} maxLength={80} />
          </Field>
        )}
        {(kind === "receipt" || kind === "payment") && v.counterparty_id && (
          <div className="field wide">
            <div className="alloc-head">
              <span className="field-label">Allocate to open items</span>
              <button type="button" className="btn ghost" onClick={autoAllocate} disabled={!items.length}>
                Oldest first
              </button>
            </div>
            {!items.length ? (
              <p className="muted small">No open items. The amount stays as an unapplied {kind === "receipt" ? "customer credit" : "supplier advance"}.</p>
            ) : (
              <table className="data compact">
                <thead>
                  <tr>
                    <th>Item</th>
                    <th>Due</th>
                    <th className="num">Open · AED</th>
                    <th className="num">Allocate</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((i) => (
                    <tr key={i.id}>
                      <td>
                        {i.number} · {i.description}
                      </td>
                      <td>{i.due_date || i.effective_date}</td>
                      <td className="num">{aed(i.residual)}</td>
                      <td className="num">
                        <input
                          className="alloc-input"
                          inputMode="decimal"
                          aria-label={"Allocate to " + i.number}
                          value={alloc[i.id] || ""}
                          onChange={(e) => setAlloc((a) => ({ ...a, [i.id]: e.target.value }))}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
            <small className="field-hint">
              Allocated AED {aed(allocated)} of {aed(cleanAmount(v.amount) || 0)}
            </small>
          </div>
        )}
        {(kind === "journal" || kind === "opening") && (
          <div className="field wide">
            <span className="field-label">Lines</span>
            <div className="journal-lines">
              {lines.map((l, i) => {
                const acct = accounts.find((a) => String(a.id) === l.account_id);
                const party = acct && ["receivable", "payable", "advance"].includes(acct.control);
                const upd = (k: keyof Line, value: string) => setLines((ls) => ls.map((x, j) => (j === i ? { ...x, [k]: value } : x)));
                return (
                  <div className="journal-line" key={i}>
                    <select aria-label={"Line " + (i + 1) + " account"} value={l.account_id} onChange={(e) => upd("account_id", e.target.value)}>
                      <option value="">Account</option>
                      {postable.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.code} {a.name}
                        </option>
                      ))}
                    </select>
                    <select aria-label={"Line " + (i + 1) + " side"} value={l.side} onChange={(e) => upd("side", e.target.value)}>
                      <option value="debit">Debit</option>
                      <option value="credit">Credit</option>
                    </select>
                    <input aria-label={"Line " + (i + 1) + " amount"} inputMode="decimal" placeholder="0.00" value={l.amount} onChange={(e) => upd("amount", e.target.value)} />
                    {party ? (
                      <select aria-label={"Line " + (i + 1) + " counterparty"} value={l.counterparty_id} onChange={(e) => upd("counterparty_id", e.target.value)}>
                        <option value="">Counterparty</option>
                        {parties
                          .filter((p) => (acct!.control === "payable" ? p.kind !== "customer" : p.kind === "customer"))
                          .map((p) => (
                            <option key={p.id} value={p.id}>
                              {p.name}
                            </option>
                          ))}
                      </select>
                    ) : (
                      <select aria-label={"Line " + (i + 1) + " project"} value={l.project_id} onChange={(e) => upd("project_id", e.target.value)}>
                        <option value="">No project</option>
                        {projects.map((p) => (
                          <option key={p.id} value={p.id}>
                            {String(p.name)}
                          </option>
                        ))}
                      </select>
                    )}
                    <button type="button" className="icon-btn ghost" aria-label={"Remove line " + (i + 1)} disabled={lines.length <= 2} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
                      <Trash2 size={16} />
                    </button>
                  </div>
                );
              })}
            </div>
            <div className="journal-foot">
              <button type="button" className="btn ghost" onClick={() => setLines((ls) => [...ls, blankLine("debit")])}>
                <Plus size={16} /> Add line
              </button>
              <span className={"journal-total" + (totals.d === totals.c && totals.d > 0 ? " ok" : " off")} aria-live="polite">
                Debits AED {aed(totals.d)} · Credits AED {aed(totals.c)}
                {totals.d === totals.c && totals.d > 0 ? " · Balanced" : " · Not balanced"}
              </span>
            </div>
          </div>
        )}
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
            {busy ? "Posting…" : "Post"}
          </button>
        </div>
        <p className="muted small wide">Posted entries are permanent. Corrections use a dated reversal.</p>
      </form>
    </Modal>
  );
}

export function ReverseForm({ user, event, onClose, onSaved }: { user: User; event: FinanceEvent; onClose: () => void; onSaved: () => void }) {
  const [date, setDate] = useState(dubaiToday());
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await fin("/events/" + event.id + "/reverse", user, "POST", { date, reason }, key.current);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={"Reverse " + event.number} onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={save}>
        <p className="wide muted">
          A reversal posts an equal and opposite entry. The original stays in the ledger. If its period is closed, date the reversal in an open period.
        </p>
        <Field label="Reversal date" required>
          <input type="date" value={date} min={event.effective_date} max={dubaiToday()} onChange={(e) => setDate(e.target.value)} />
        </Field>
        <Field label="Reason" required wide>
          <input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} required />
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
          <button className="btn danger" disabled={busy || reason.trim().length < 3}>
            {busy ? "Reversing…" : "Post reversal"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Any founder can draft and submit an expense request. Only finance approves and records it. */
export function RequestForm({
  user,
  categories,
  existing,
  preset,
  onClose,
  onSaved,
}: {
  user: User;
  categories: Category[];
  existing?: ExpenseRequest;
  preset?: Partial<Record<string, string>>;
  onClose: () => void;
  onSaved: (id: number) => void;
}) {
  const [v, setV] = useState<Record<string, string>>(() => ({
    title: existing?.title || "",
    amount: existing?.amount || "",
    expense_date: existing?.expense_date || dubaiToday(),
    category_id: existing ? String(existing.category_id) : "",
    project_id: existing?.project_id ? String(existing.project_id) : "",
    supplier: existing?.supplier || "",
    paid_by: existing?.paid_by || "company",
    description: existing?.description || "",
    receipt_note: existing?.receipt_note || "",
    ...preset,
  }));
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const projects = useProjects(user);
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  const cat = categories.find((c) => String(c.id) === v.category_id);

  async function save(submit: boolean) {
    setError("");
    if (!validAmount(v.amount)) return setError("Enter a positive AED amount with up to two decimals.");
    if (!v.category_id) return setError("Choose a category.");
    setBusy(true);
    const body = {
      title: v.title,
      amount: cleanAmount(v.amount),
      expense_date: v.expense_date,
      category_id: Number(v.category_id),
      project_id: num(v.project_id),
      supplier: v.supplier,
      paid_by: v.paid_by,
      description: v.description,
      receipt_note: v.receipt_note,
    };
    try {
      let id = existing?.id;
      if (existing) {
        await fin("/requests/" + existing.id, user, "PATCH", { ...body, version: existing.version });
      } else {
        id = (await fin<{ id: number }>("/requests", user, "POST", { ...body, submit: false }, key.current)).id;
      }
      if (file) await fin("/requests/" + id + "/files", user, "POST", file, undefined, file.name);
      if (submit) {
        const fresh = await fin<ExpenseRequest>("/requests/" + id, user);
        await fin("/requests/" + id + "/submit", user, "POST", { version: fresh.version });
      }
      onSaved(id!);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={existing ? "Edit expense request" : "New expense request"} onClose={onClose} busy={busy}>
      <form
        className="form-grid"
        onSubmit={(e) => {
          e.preventDefault();
          save(true);
        }}
      >
        <Field label="What was it for?" required wide>
          <input value={v.title} onChange={(e) => set("title", e.target.value)} minLength={3} maxLength={160} required />
        </Field>
        <Field label="Amount (AED)" required>
          <input inputMode="decimal" placeholder="0.00" value={v.amount} onChange={(e) => set("amount", e.target.value)} required />
        </Field>
        <Field label="Expense date" required>
          <input type="date" value={v.expense_date} max={dubaiToday()} onChange={(e) => set("expense_date", e.target.value)} />
        </Field>
        <Field label="Category" required>
          <select value={v.category_id} onChange={(e) => set("category_id", e.target.value)} required>
            <option value="">Choose category</option>
            {categories
              .filter((c) => c.active)
              .map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
          </select>
        </Field>
        <Field label="Who paid?" required hint="Choose 'I paid personally' to be reimbursed.">
          <select value={v.paid_by} onChange={(e) => set("paid_by", e.target.value)}>
            <option value="company">Supplier bills the company</option>
            <option value="claimant">I paid personally</option>
          </select>
        </Field>
        <Field label="Supplier">
          <input value={v.supplier} onChange={(e) => set("supplier", e.target.value)} />
        </Field>
        <ProjectSelect value={v.project_id} onChange={(x) => set("project_id", x)} projects={projects} />
        <Field label="Details" wide hint={cat?.misc ? "Miscellaneous categories need at least 10 characters here." : undefined}>
          <textarea rows={3} value={v.description} onChange={(e) => set("description", e.target.value)} />
        </Field>
        <Field label="Receipt" hint="PDF, PNG, JPEG or TXT up to 1 MiB, scanned before saving.">
          <input type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => setFile(e.target.files?.[0] || null)} />
        </Field>
        <Field label="No receipt? Explain" hint="Documented exception when there is no receipt.">
          <input value={v.receipt_note} onChange={(e) => set("receipt_note", e.target.value)} maxLength={500} />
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
          <button type="button" className="btn" onClick={() => save(false)} disabled={busy}>
            Save draft
          </button>
          <button className="btn primary" disabled={busy}>
            {busy ? "Saving…" : "Submit to finance"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function RecordRequestForm({ user, req, accounts, onClose, onSaved }: { user: User; req: ExpenseRequest; accounts: Account[]; onClose: () => void; onSaved: () => void }) {
  const personal = req.paid_by === "claimant";
  const [v, setV] = useState<Record<string, string>>({
    date: dubaiToday(),
    treatment: personal ? "payable" : "paid",
    cash_account_id: String(accounts.find((a) => a.control === "bank" && a.active)?.id ?? ""),
    reimburse_from: "",
    due_date: "",
    reference: "",
    prepaid_months: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  useDefaultBank(accounts, v.cash_account_id, (x) => set("cash_account_id", x));
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await fin(
        "/requests/" + req.id + "/record",
        user,
        "POST",
        {
          version: req.version,
          date: v.date,
          treatment: v.treatment,
          cash_account_id: v.treatment === "paid" ? num(v.cash_account_id) : null,
          due_date: v.treatment === "payable" ? v.due_date || null : null,
          reference: v.reference,
          prepaid_months: v.prepaid_months ? Number(v.prepaid_months) : null,
          reimburse_from: personal ? num(v.reimburse_from) : null,
        },
        key.current,
      );
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={"Record · " + req.title} onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={save}>
        <p className="wide muted">
          AED {aed(req.amount)} · {req.category} · {personal ? `paid personally by ${req.claimant}` : req.supplier || "company expense"}
        </p>
        <Field label="Posting date" required>
          <input type="date" value={v.date} min={req.expense_date} max={dubaiToday()} onChange={(e) => set("date", e.target.value)} />
        </Field>
        {personal ? (
          <CashSelect label="Reimburse now from" required={false} value={v.reimburse_from} onChange={(x) => set("reimburse_from", x)} accounts={accounts} />
        ) : (
          <>
            <Field label="Payment" required>
              <select value={v.treatment} onChange={(e) => set("treatment", e.target.value)}>
                <option value="paid">Paid now</option>
                <option value="payable">Payable (supplier bill)</option>
              </select>
            </Field>
            {v.treatment === "paid" ? (
              <CashSelect label="Paid from" value={v.cash_account_id} onChange={(x) => set("cash_account_id", x)} accounts={accounts} />
            ) : (
              <Field label="Due date">
                <input type="date" value={v.due_date} onChange={(e) => set("due_date", e.target.value)} />
              </Field>
            )}
          </>
        )}
        <Field label="Supplier or bank reference">
          <input value={v.reference} onChange={(e) => set("reference", e.target.value)} />
        </Field>
        <Field label="Prepaid months" hint="Leave empty to expense now.">
          <input type="number" min={2} max={60} value={v.prepaid_months} onChange={(e) => set("prepaid_months", e.target.value)} />
        </Field>
        {personal && <p className="wide muted small">The expense is owed to the founder first. Choose an account to pay the reimbursement in the same step, or pay it later as a supplier payment.</p>}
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
            {busy ? "Posting…" : "Post expense"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Statement lines are pasted as CSV: date,description,amount[,reference]. */
export function parseStatement(text: string) {
  return text
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l && !/^date\s*,/i.test(l))
    .map((l) => {
      // Minimal CSV: quoted fields may contain commas, e.g. "2,000.00".
      const cells = [...l.matchAll(/("([^"]|"")*"|[^,]*)(,|$)/g)]
        .map((m) => m[1].replace(/^"|"$/g, "").replace(/""/g, '"').trim())
        .slice(0, 4);
      const [date, description, amount, reference = ""] = cells;
      return { date, description, amount: (amount || "").replace(/[^\d.-]/g, ""), reference };
    });
}

export function StatementForm({ user, accounts, onClose, onSaved }: { user: User; accounts: Account[]; onClose: () => void; onSaved: (id: number) => void }) {
  const [v, setV] = useState<Record<string, string>>({ account_id: String(accounts.find((a) => a.control === "bank")?.id ?? ""), reference: "", start_date: "", end_date: "", opening: "", closing: "", lines: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  useDefaultBank(accounts, v.account_id, (x) => set("account_id", x));
  const parsed = parseStatement(v.lines);
  const sum = parsed.reduce((s, l) => s + Number(l.amount || 0), 0);
  const expected = Math.round((Number(v.opening || 0) + sum) * 100) / 100;
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await fin<{ id: number }>(
        "/statements",
        user,
        "POST",
        { account_id: Number(v.account_id), reference: v.reference, start_date: v.start_date, end_date: v.end_date, opening: cleanAmount(v.opening), closing: cleanAmount(v.closing), lines: parsed },
        key.current,
      );
      onSaved(r.id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Import bank statement" onClose={onClose} busy={busy} wide>
      <form className="form-grid" onSubmit={save}>
        <CashSelect label="Account" value={v.account_id} onChange={(x) => set("account_id", x)} accounts={accounts} />
        <Field label="Statement reference" required>
          <input value={v.reference} onChange={(e) => set("reference", e.target.value)} required placeholder="e.g. NOV-2026" />
        </Field>
        <Field label="From" required>
          <input type="date" value={v.start_date} onChange={(e) => set("start_date", e.target.value)} required />
        </Field>
        <Field label="To" required>
          <input type="date" value={v.end_date} max={dubaiToday()} onChange={(e) => set("end_date", e.target.value)} required />
        </Field>
        <Field label="Opening balance (AED)" required>
          <input inputMode="decimal" value={v.opening} onChange={(e) => set("opening", e.target.value)} required />
        </Field>
        <Field label="Closing balance (AED)" required>
          <input inputMode="decimal" value={v.closing} onChange={(e) => set("closing", e.target.value)} required />
        </Field>
        <Field label="Statement lines" wide hint="One per line: date,description,amount,reference. Money out is negative. Example: 2026-11-03,Card fee,-25.00,FEE881">
          <textarea rows={6} value={v.lines} onChange={(e) => set("lines", e.target.value)} className="mono" />
        </Field>
        <p className={"wide small " + (v.closing && expected === Number(v.closing) ? "ok-text" : "muted")} aria-live="polite">
          {parsed.length} line(s) · opening + lines = AED {aed(expected)}
          {v.closing ? (expected === Number(v.closing) ? " · matches closing" : " · does not match closing AED " + aed(v.closing)) : ""}
        </p>
        {error && (
          <p className="form-error wide" role="alert">
            {error}
          </p>
        )}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className="btn primary" disabled={busy || !parsed.length}>
            {busy ? "Importing…" : "Import statement"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function AccountForm({ user, onClose, onSaved }: { user: User; onClose: () => void; onSaved: () => void }) {
  const [v, setV] = useState<Record<string, string>>({ code: "", name: "", kind: "asset", control: "bank", term: "current", cash_flow: "operating", description: "", bank_name: "", account_mask: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await fin("/accounts", user, "POST", v, key.current);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="New account" onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={save}>
        <Field label="Code" required hint="Four digits, e.g. 1020.">
          <input value={v.code} onChange={(e) => set("code", e.target.value)} pattern="\d{4}" required />
        </Field>
        <Field label="Name" required>
          <input value={v.name} onChange={(e) => set("name", e.target.value)} required />
        </Field>
        <Field label="Type" required>
          <select value={v.kind} onChange={(e) => set("kind", e.target.value)}>
            {["asset", "liability", "equity", "income", "expense"].map((k) => (
              <option key={k} value={k}>
                {k[0].toUpperCase() + k.slice(1)}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Use" required>
          <select value={v.control} onChange={(e) => set("control", e.target.value)}>
            <option value="none">General ledger</option>
            <option value="bank">Bank account</option>
            <option value="cash">Cash / petty cash</option>
          </select>
        </Field>
        {v.control === "bank" && (
          <>
            <Field label="Bank">
              <input value={v.bank_name} onChange={(e) => set("bank_name", e.target.value)} />
            </Field>
            <Field label="Last 4 characters" hint="Full account numbers are never stored.">
              <input value={v.account_mask} onChange={(e) => set("account_mask", e.target.value)} maxLength={4} />
            </Field>
          </>
        )}
        <Field label="Balance sheet">
          <select value={v.term} onChange={(e) => set("term", e.target.value)}>
            <option value="current">Current</option>
            <option value="non_current">Non-current</option>
          </select>
        </Field>
        <Field label="Cash-flow class" hint="Used when cash moves against this account.">
          <select value={v.cash_flow} onChange={(e) => set("cash_flow", e.target.value)}>
            <option value="operating">Operating</option>
            <option value="investing">Investing</option>
            <option value="financing">Financing</option>
          </select>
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
            Create account
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function CategoryForm({ user, accounts, onClose, onSaved }: { user: User; accounts: Account[]; onClose: () => void; onSaved: () => void }) {
  const [v, setV] = useState({ code: "", name: "", account_id: "", misc: false, description: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await fin("/categories", user, "POST", { ...v, code: v.code.toUpperCase(), account_id: Number(v.account_id) }, key.current);
      onSaved();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="New expense category" onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={save}>
        <Field label="Code" required hint="2–12 capitals, digits or dashes, e.g. MISC-GIFT.">
          <input value={v.code} onChange={(e) => setV({ ...v, code: e.target.value })} required />
        </Field>
        <Field label="Name" required>
          <input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} required />
        </Field>
        <Field label="Expense account" required>
          <select value={v.account_id} onChange={(e) => setV({ ...v, account_id: e.target.value })} required>
            <option value="">Choose account</option>
            {accounts
              .filter((a) => a.kind === "expense" && a.active)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.code} {a.name}
                </option>
              ))}
          </select>
        </Field>
        <Field label="Miscellaneous" hint="Requires a description and a receipt or documented exception.">
          <select value={v.misc ? "yes" : ""} onChange={(e) => setV({ ...v, misc: !!e.target.value })}>
            <option value="">No</option>
            <option value="yes">Yes</option>
          </select>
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
            Create category
          </button>
        </div>
      </form>
    </Modal>
  );
}
