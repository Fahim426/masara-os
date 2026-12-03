import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Download, FilePlus2, Plus, Search, Trash2 } from "lucide-react";
import { useShell } from "../shell/Shell";
import { navigate, useLocation } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate, dubaiToday, type Row } from "../crm/model";
import { Modal } from "../projects/Forms";
import { aed, cleanAmount, fin, validAmount } from "../finance/api";
import { Field } from "../finance/Forms";
import type { User } from "../data";
import {
  bill, docWord, pdfHref, previewHref, statusLabel,
  type DocDetail, type DocKind, type DocRow, type Payment, type Plan,
} from "./api";
import "../finance/finance.css";
import "./billing.css";

type Option = { id: number; name: string };
type LineDraft = { title: string; description: string; quantity: string; rate: string; discount_kind: string; discount_value: string };
const blankLine = (): LineDraft => ({ title: "", description: "", quantity: "1", rate: "", discount_kind: "none", discount_value: "0" });
const discounts: [string, string][] = [["none", "No discount"], ["percent", "Percentage"], ["fixed", "Fixed amount (AED)"], ["complimentary", "Complimentary"]];

function statusKind(s: string) {
  return s === "paid" || s === "accepted" ? "ok" : s === "overdue" || s === "rejected" || s === "void" ? "bad" : s === "partial" || s === "expired" ? "warn" : "";
}
export function StatusPill({ status }: { status: string }) {
  return <span className={"status-pill " + statusKind(status)}>{statusLabel[status] || status}</span>;
}

function useOptions(path: string, user: User) {
  const [items, setItems] = useState<Option[]>([]);
  useEffect(() => {
    fetch("/api/erp/v1" + path, { headers: { "X-CSRF-Token": user.csrf } })
      .then((r) => (r.ok ? r.json() : { items: [] }))
      .then((r) => setItems((r.items || []).map((x: Row) => ({ id: x.id, name: String(x.name || x.title || x.company || x.id) }))))
      .catch(() => setItems([]));
  }, [path, user]);
  return items;
}

function useParams() {
  const loc = useLocation();
  return new URLSearchParams(loc.split("?")[1] || "");
}
function setParams(patch: Record<string, string | null>) {
  const p = new URLSearchParams(location.search);
  for (const [k, v] of Object.entries(patch)) {
    if (v === null) p.delete(k);
    else p.set(k, v);
  }
  const s = p.toString();
  navigate(location.pathname + (s ? "?" + s : ""), true);
}

/* ------------------------------------------------------------------ workspace */

export function Billing({ kind }: { kind: "quotation" | "invoice" }) {
  const { user } = useShell();
  const params = useParams();
  const view = params.get("view") || (kind === "quotation" ? "quotations" : "invoices");
  const seat = user.canWriteFinance;
  const [tick, setTick] = useState(0);
  const [message, setMessage] = useState<{ text: string; error?: boolean }>();
  const open = params.get("doc") ? Number(params.get("doc")) : undefined;
  const editing = params.get("edit") ? Number(params.get("edit")) : undefined;
  const creating = params.get("new") === "1";
  const refresh = (text?: string) => {
    if (text) setMessage({ text });
    setTick((n) => n + 1);
  };
  const noun = kind === "quotation" ? "quotation" : "invoice";
  const views: [string, string][] =
    kind === "quotation"
      ? [["quotations", "Quotations"]]
      : [["invoices", "Invoices"], ["payments", "Payments & receipts"], ["credit_notes", "Credit notes"]];
  return (
    <div className="page finance billing">
      <div className="page-head">
        <div>
          <h1>{kind === "quotation" ? "Quotations" : "Invoices & payments"}</h1>
          <p>
            {kind === "quotation"
              ? "Prepare, issue and revise quotations. Quotations carry no accounting; revenue is recognized only when invoices are issued."
              : "Advance, milestone and final invoices, customer payments, receipts and credit notes. Every issue posts to the ledger exactly once."}
          </p>
        </div>
        <div className="head-actions">
          {(kind === "quotation" || seat) && view !== "payments" && view !== "credit_notes" && (
            <button className="btn primary" onClick={() => setParams({ new: "1", doc: null })}>
              <Plus size={16} aria-hidden /> New {noun}
            </button>
          )}
          {seat && kind === "invoice" && view === "payments" && (
            <button className="btn primary" onClick={() => setParams({ pay: "1" })}>
              <Plus size={16} aria-hidden /> Record payment
            </button>
          )}
        </div>
      </div>
      {!seat && (
        <p className="muted small" role="note">
          You can read finance and prepare quotation drafts. Only the finance founder issues, accepts, invoices and records payments.
        </p>
      )}
      {message && (
        <div className={"toast" + (message.error ? " error" : "")} role={message.error ? "alert" : "status"}>
          {message.text}
        </div>
      )}
      {views.length > 1 && (
        <div className="toolbar">
          <span className="seg" role="group" aria-label="Billing views">
            {views.map(([k, l]) => (
              <button key={k} aria-pressed={view === k} onClick={() => setParams({ view: k === "invoices" ? null : k, doc: null })}>
                {l}
              </button>
            ))}
          </span>
        </div>
      )}
      {view === "payments" ? (
        <Payments tick={tick} refresh={refresh} onOpen={(id) => setParams({ doc: String(id) })} />
      ) : (
        <DocList kind={view === "credit_notes" ? "credit_note" : kind} initial={params.get("status") || params.get("state") || ""} tick={tick} onOpen={(id) => setParams({ doc: String(id) })} />
      )}
      {open && !creating && !editing && (
        <DocDetailDialog
          id={open}
          onClose={() => setParams({ doc: null })}
          refresh={refresh}
          onError={(text) => setMessage({ text, error: true })}
        />
      )}
      {(creating || editing) && (
        <Editor
          kind={kind}
          editId={editing}
          presetParent={params.get("parent") ? Number(params.get("parent")) : undefined}
          presetType={params.get("type") || undefined}
          onClose={() => setParams({ new: null, edit: null, parent: null, type: null })}
          onSaved={(id, text) => {
            setParams({ new: null, edit: null, parent: null, type: null, doc: String(id) });
            refresh(text);
          }}
        />
      )}
      {params.get("pay") === "1" && seat && (
        <PaymentDialog
          presetInvoice={params.get("invoice") ? Number(params.get("invoice")) : undefined}
          onClose={() => setParams({ pay: null, invoice: null })}
          onSaved={(text) => {
            setParams({ pay: null, invoice: null, view: "payments" });
            refresh(text);
          }}
        />
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ lists */

function DocList({ kind, tick, onOpen, initial = "" }: { kind: DocKind; tick: number; onOpen: (id: number) => void; initial?: string }) {
  const { user } = useShell();
  const [rows, setRows] = useState<DocRow[]>();
  const [error, setError] = useState("");
  const [status, setStatus] = useState(initial);
  const [q, setQ] = useState("");
  const [needle, setNeedle] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setNeedle(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    setRows(undefined);
    setError("");
    const qs = new URLSearchParams({ kind, size: "200" });
    if (status) qs.set("status", status);
    if (needle) qs.set("q", needle);
    bill<{ items: DocRow[] }>("/documents?" + qs, user)
      .then((r) => setRows(r.items))
      .catch((e) => setError((e as Error).message));
  }, [user, kind, status, needle, tick]);
  const filters: [string, string][] =
    kind === "quotation"
      ? [["", "All"], ["draft", "Drafts"], ["issued", "Issued"], ["accepted", "Accepted"], ["rejected", "Declined"], ["expired", "Expired"]]
      : kind === "invoice"
        ? [["", "All"], ["draft", "Drafts"], ["issued", "Unpaid"], ["partial", "Part paid"], ["overdue", "Overdue"], ["paid", "Paid"], ["void", "Void"]]
        : [];
  const outstanding = (rows || []).filter((r) => r.kind === "invoice" && ["issued", "partial", "overdue"].includes(r.status_effective)).reduce((a, r) => a + Number(r.balance || 0), 0);
  const overdue = (rows || []).filter((r) => r.status_effective === "overdue").reduce((a, r) => a + Number(r.balance || 0), 0);
  return (
    <>
      {kind === "invoice" && rows && !status && !needle && (
        <section className="metric-grid" aria-label="Collections">
          <div className="kpi"><span className="kpi-label">Outstanding</span><strong>AED {aed(outstanding)}</strong><span className="kpi-sub">Unpaid issued invoices</span></div>
          <div className={"kpi" + (overdue ? " alert" : "")}><span className="kpi-label">Overdue</span><strong>AED {aed(overdue)}</strong><span className="kpi-sub">Past due date</span></div>
          <div className="kpi"><span className="kpi-label">Invoices</span><strong>{rows.length}</strong><span className="kpi-sub">All statuses</span></div>
        </section>
      )}
      <div className="toolbar">
        {filters.length > 0 && (
          <span className="seg" role="group" aria-label="Status filter">
            {filters.map(([k, l]) => (
              <button key={k} aria-pressed={status === k} onClick={() => setStatus(k)}>{l}</button>
            ))}
          </span>
        )}
        <label className="search-box">
          <Search size={15} aria-hidden />
          <input type="search" placeholder="Search number, client or title" aria-label="Search documents" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      <Card title={kind === "credit_note" ? "Credit notes" : docWord[kind] + "s"} sub={rows ? `${rows.length} shown` : ""} badge={<Badge kind="live">Live</Badge>} className="flush">
        {error ? (
          <ErrorState message={error} />
        ) : !rows ? (
          <Skeleton className="list" />
        ) : !rows.length ? (
          <Empty title={`No ${docWord[kind].toLowerCase()}s yet`} text="Documents appear here as soon as they are created." />
        ) : (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr>
                  <th>Number</th>
                  <th>Client</th>
                  <th className="hide-sm">Date</th>
                  <th className="hide-sm">{kind === "quotation" ? "Valid until" : "Due"}</th>
                  <th className="num">Total (AED)</th>
                  {kind === "invoice" && <th className="num hide-sm">Balance</th>}
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <button className="rowlink linkish" onClick={() => onOpen(r.id)}>
                        {r.number || "Draft #" + r.id}
                      </button>
                      <small className="muted block-sm">
                        {r.title || (r.inv_type ? r.inv_type + " invoice" : "")}
                        {r.kind === "quotation" && r.revision > 1 ? ` · revision ${r.revision}` : ""}
                      </small>
                    </td>
                    <td>{r.client_name || "—"}</td>
                    <td className="hide-sm">{r.issue_date ? dubaiDate(r.issue_date) : "—"}</td>
                    <td className="hide-sm">{r.due_date ? dubaiDate(r.due_date) : "—"}</td>
                    <td className="num">{aed(r.total)}</td>
                    {kind === "invoice" && <td className="num hide-sm">{r.status === "draft" || r.status === "void" ? "—" : aed(r.balance)}</td>}
                    <td>
                      <StatusPill status={r.status_effective} />
                      {r.overdue_days ? <small className="muted block-sm">{r.overdue_days} days late</small> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}

function Payments({ tick, refresh, onOpen }: { tick: number; refresh: (t?: string) => void; onOpen: (id: number) => void }) {
  const { user } = useShell();
  const [rows, setRows] = useState<Payment[]>();
  const [error, setError] = useState("");
  const [reverse, setReverse] = useState<Payment>();
  useEffect(() => {
    bill<Payment[]>("/payments", user).then(setRows).catch((e) => setError((e as Error).message));
  }, [user, tick]);
  return (
    <>
      <Card title="Customer payments" sub={rows ? `${rows.length} recorded` : ""} badge={<Badge kind="live">Live</Badge>} className="flush">
        {error ? (
          <ErrorState message={error} />
        ) : !rows ? (
          <Skeleton className="list" />
        ) : !rows.length ? (
          <Empty title="No payments recorded" text="Payments are recorded against issued invoices. Any excess becomes a customer advance." />
        ) : (
          <div className="table-scroll">
            <table className="data">
              <thead>
                <tr><th>Payment</th><th>Customer</th><th className="hide-sm">Method</th><th className="num">Amount (AED)</th><th>Receipt</th><th /></tr>
              </thead>
              <tbody>
                {rows.map((p) => (
                  <tr key={p.id} className={p.reversed ? "inactive" : ""}>
                    <td><b>{p.number}</b><small className="muted block-sm">{dubaiDate(p.effective_date)}{p.reversed ? " · reversed" : ""}</small></td>
                    <td>{p.customer}</td>
                    <td className="hide-sm">{p.method}{p.reference ? " · " + p.reference : ""}</td>
                    <td className="num">{aed(p.amount)}</td>
                    <td>{p.receipt_id ? <button className="rowlink linkish" onClick={() => onOpen(p.receipt_id!)}>View receipt</button> : "—"}</td>
                    <td>{user.canWriteFinance && !p.reversed && <button className="btn ghost" onClick={() => setReverse(p)}>Reverse</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {reverse && (
        <ReasonDialog
          title={`Reverse payment ${reverse.number}`}
          confirm="Reverse payment"
          hint="The receipt stays on file. The invoices it settled become outstanding again."
          run={(d, reason) => bill(`/payments/${reverse.id}/reverse`, user, "POST", { date: d, reason })}
          onClose={() => setReverse(undefined)}
          onDone={() => {
            setReverse(undefined);
            refresh("Payment reversed.");
          }}
        />
      )}
    </>
  );
}

/* ------------------------------------------------------------------ generic dialogs */

function ReasonDialog({ title, confirm, hint, run, onClose, onDone }: { title: string; confirm: string; hint?: string; run: (date: string, reason: string) => Promise<unknown>; onClose: () => void; onDone: () => void }) {
  const [date, setDate] = useState(dubaiToday());
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  void key;
  async function go() {
    setBusy(true);
    setError("");
    try {
      await run(date, reason);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={title} onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); go(); }}>
        {hint && <p className="wide muted">{hint}</p>}
        <Field label="Effective date" required><input type="date" value={date} max={dubaiToday()} onChange={(e) => setDate(e.target.value)} required /></Field>
        <Field label="Reason" required wide><input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={300} required /></Field>
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy}>{busy ? "Working…" : confirm}</button>
        </div>
      </form>
    </Modal>
  );
}

function DateDialog({ title, confirm, hint, run, onClose, onDone }: { title: string; confirm: string; hint: string; run: (date: string, key: string) => Promise<unknown>; onClose: () => void; onDone: () => void }) {
  const [date, setDate] = useState(dubaiToday());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  async function go() {
    setBusy(true);
    setError("");
    try {
      await run(date, key.current);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={title} onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <p className="wide muted">{hint}</p>
        <Field label="Document date" required><input type="date" value={date} max={dubaiToday()} onChange={(e) => setDate(e.target.value)} required /></Field>
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy}>{busy ? "Working…" : confirm}</button>
        </div>
      </form>
    </Modal>
  );
}

/* ------------------------------------------------------------------ detail */

type Act = "issue" | "accept" | "reject" | "void" | "credit" | "refund" | "apply" | "discard" | "revise";

function DocDetailDialog({ id, onClose, refresh, onError }: { id: number; onClose: () => void; refresh: (t?: string) => void; onError: (t: string) => void }) {
  const { user } = useShell();
  const seat = user.canWriteFinance;
  const [d, setD] = useState<DocDetail>();
  const [error, setError] = useState("");
  const [act, setAct] = useState<Act>();
  const [v, setV] = useState(0);
  useEffect(() => {
    setD(undefined);
    setError("");
    bill<DocDetail>("/documents/" + id, user).then(setD).catch((e) => setError((e as Error).message));
  }, [id, user, v]);
  const reload = (text?: string) => {
    setAct(undefined);
    setV((n) => n + 1);
    refresh(text);
  };
  const route = d?.kind === "quotation" ? "quotations" : "invoices";
  async function revise() {
    try {
      const r = await bill<{ id: number }>(`/quotations/${id}/revise`, user, "POST", {});
      refresh("Revision created as a new draft.");
      setParams({ doc: String(r.id) });
    } catch (e) {
      onError((e as Error).message);
    }
  }
  return (
    <Modal title={d ? `${docWord[d.kind]} ${d.number || "draft"}` : "Document"} onClose={onClose} wide>
      {error ? (
        <ErrorState message={error} />
      ) : !d ? (
        <Skeleton className="list" />
      ) : (
        <div className="doc-split">
          <div className="doc-side">
            <div className="doc-meta">
              <StatusPill status={d.status_effective} />
              <dl className="facts">
                <div><dt>Client</dt><dd>{d.client_name || "—"}</dd></div>
                {d.title && <div><dt>Subject</dt><dd>{d.title}</dd></div>}
                <div><dt>Total</dt><dd>AED {aed(d.total)}</dd></div>
                {d.kind === "invoice" && d.status !== "draft" && d.status !== "void" && (
                  <>
                    <div><dt>Settled</dt><dd>AED {aed(d.settled)}</dd></div>
                    <div><dt>Balance</dt><dd><b>AED {aed(d.balance)}</b></dd></div>
                    {Number(d.credited) > 0 && <div><dt>Credited</dt><dd>AED {aed(d.credited)}</dd></div>}
                  </>
                )}
                {d.parent && <div><dt>From</dt><dd><button className="rowlink linkish" onClick={() => setParams({ doc: String(d.parent!.id) })}>{d.parent.number}</button></dd></div>}
                {d.accepted_by_name && <div><dt>Accepted by</dt><dd>{d.accepted_by_name}</dd></div>}
                {d.closed_reason && <div><dt>Reason</dt><dd>{d.closed_reason}</dd></div>}
                {d.unapplied !== undefined && <div><dt>Unapplied credit</dt><dd>AED {aed(d.unapplied)}</dd></div>}
              </dl>
            </div>
            <div className="doc-actions">
              <a className="btn" href={pdfHref(d.id)} download><Download size={15} aria-hidden /> PDF</a>
              {d.status === "draft" && (
                <>
                  <button className="btn" onClick={() => setParams({ edit: String(d.id), doc: null })}>Edit draft</button>
                  {seat && <button className="btn primary" onClick={() => setAct("issue")}>Issue {d.kind}</button>}
                  <button className="btn ghost" onClick={() => setAct("discard")}><Trash2 size={15} aria-hidden /> Discard</button>
                </>
              )}
              {d.kind === "quotation" && d.status === "issued" && seat && (
                <>
                  <button className="btn primary" onClick={() => setAct("accept")}>Mark accepted</button>
                  <button className="btn" onClick={() => setAct("reject")}>Mark declined</button>
                  <button className="btn" onClick={revise}>Revise</button>
                </>
              )}
              {d.kind === "quotation" && d.status === "accepted" && seat && (
                <button className="btn primary" onClick={() => navigate(`/admin/invoices?new=1&parent=${d.id}`)}>
                  <FilePlus2 size={15} aria-hidden /> Create invoice
                </button>
              )}
              {d.kind === "invoice" && ["issued", "partial", "overdue"].includes(d.status_effective) && seat && (
                <>
                  <button className="btn primary" onClick={() => navigate(`/admin/invoices?pay=1&invoice=${d.id}&view=payments`)}>Record payment</button>
                  <button className="btn" onClick={() => setAct("credit")}>Credit note</button>
                </>
              )}
              {d.kind === "invoice" && d.status === "issued" && seat && !d.payments?.length && (
                <button className="btn ghost" onClick={() => setAct("void")}>Void invoice</button>
              )}
              {d.kind === "credit_note" && Number(d.unapplied) > 0 && seat && (
                <>
                  <button className="btn" onClick={() => setAct("apply")}>Apply to invoice</button>
                  <button className="btn" onClick={() => setAct("refund")}>Refund</button>
                </>
              )}
            </div>
            {d.kind === "quotation" && d.plan && <PlanBox plan={d.plan} />}
            {d.revisions && d.revisions.length > 1 && (
              <section aria-label="Revisions"><h3>Revisions</h3><ul className="plain">{d.revisions.map((r) => (
                <li key={r.id}><button className="rowlink linkish" onClick={() => setParams({ doc: String(r.id) })}>{r.number || "Draft"}</button> · {statusLabel[r.status] || r.status}</li>
              ))}</ul></section>
            )}
            {d.invoices && d.invoices.length > 0 && (
              <section aria-label="Invoices"><h3>Invoices</h3><ul className="plain">{d.invoices.map((r) => (
                <li key={r.id}><button className="rowlink linkish" onClick={() => setParams({ doc: String(r.id) })}>{r.number || "Draft"}</button> · {r.inv_type} · AED {aed(r.total)} · {statusLabel[r.status_effective]}</li>
              ))}</ul></section>
            )}
            {d.credit_notes && d.credit_notes.length > 0 && (
              <section aria-label="Credit notes"><h3>Credit notes</h3><ul className="plain">{d.credit_notes.map((r) => (
                <li key={r.id}><button className="rowlink linkish" onClick={() => setParams({ doc: String(r.id) })}>{r.number}</button> · AED {aed(r.total)}</li>
              ))}</ul></section>
            )}
            {d.payments && d.payments.length > 0 && (
              <section aria-label="Payments"><h3>Payments</h3><ul className="plain">{d.payments.map((p) => (
                <li key={p.id}>{p.number} · {dubaiDate(p.effective_date)} · AED {aed(p.applied)}{p.reversed ? " (reversed)" : ""}</li>
              ))}</ul></section>
            )}
            <section aria-label="History"><h3>History</h3><ul className="plain muted small">{d.events.slice(0, 8).map((e) => (
              <li key={e.id}>{e.summary} · {e.actor_name || "System"}</li>
            ))}</ul></section>
          </div>
          <DocFrame title={`${docWord[d.kind]} preview`} src={previewHref(d.id)} />
        </div>
      )}
      {d && act === "issue" && (
        <DateDialog
          title={`Issue ${d.kind}`}
          confirm="Issue"
          hint={d.kind === "invoice" ? "Issuing assigns the number and posts to the ledger. It cannot be edited afterwards." : "Issuing assigns the number and freezes the content. Revise it later if terms change."}
          run={(date, key) => bill(`/${route}/${d.id}/issue`, user, "POST", { date, version: d.version }, key)}
          onClose={() => setAct(undefined)}
          onDone={() => reload(`${docWord[d.kind]} issued.`)}
        />
      )}
      {d && act === "discard" && (
        <Modal title="Discard draft" onClose={() => setAct(undefined)}>
          <p>This draft has no number and has not been posted. Discard it?</p>
          <div className="form-actions">
            <button className="btn ghost" onClick={() => setAct(undefined)}>Keep draft</button>
            <button className="btn primary" onClick={async () => {
              try { await bill(`/documents/${d.id}`, user, "DELETE"); setAct(undefined); setParams({ doc: null }); refresh("Draft discarded."); } catch (e) { onError((e as Error).message); setAct(undefined); }
            }}>Discard</button>
          </div>
        </Modal>
      )}
      {d && act === "accept" && <AcceptDialog d={d} onClose={() => setAct(undefined)} onDone={(t) => reload(t)} />}
      {d && act === "reject" && (
        <ReasonDialog
          title="Mark quotation declined" confirm="Mark declined" hint="Record why the client declined. The lead stays open for follow-up."
          run={(_, reason) => bill(`/quotations/${d.id}/reject`, user, "POST", { reason })}
          onClose={() => setAct(undefined)} onDone={() => reload("Quotation marked declined.")}
        />
      )}
      {d && act === "void" && (
        <ReasonDialog
          title={`Void invoice ${d.number}`} confirm="Void invoice" hint="Posts a reversing entry. Only invoices with no payments or credits can be voided."
          run={(date, reason) => bill(`/invoices/${d.id}/void`, user, "POST", { date, reason })}
          onClose={() => setAct(undefined)} onDone={() => reload("Invoice voided.")}
        />
      )}
      {d && act === "credit" && <CreditDialog d={d} onClose={() => setAct(undefined)} onDone={(t) => reload(t)} />}
      {d && (act === "refund" || act === "apply") && <CreditUseDialog d={d} mode={act} onClose={() => setAct(undefined)} onDone={(t) => reload(t)} />}
    </Modal>
  );
}

/** A4 page (794 px wide) scaled to the available width; the same server HTML that becomes the PDF. */
function DocFrame({ title, src, srcDoc }: { title: string; src?: string; srcDoc?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(794);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth || 794));
    ro.observe(el);
    setW(el.clientWidth || 794);
    return () => ro.disconnect();
  }, []);
  const scale = Math.min(1, w / 794);
  const h = Math.round(Math.min(window.innerHeight * 0.78, 1123 * scale));
  return (
    <div ref={ref} className="doc-frame-wrap" style={{ height: h }}>
      <iframe title={title} src={src} srcDoc={srcDoc} sandbox="" style={{ width: 794, height: Math.round(h / scale), transform: `scale(${scale})` }} />
    </div>
  );
}

function PlanBox({ plan }: { plan: Plan }) {
  return (
    <section aria-label="Billing plan" className="plan-box">
      <h3>Billing progress</h3>
      <dl className="facts">
        <div><dt>Quotation total</dt><dd>AED {aed(plan.quotation_total)}</dd></div>
        <div><dt>Advance invoiced</dt><dd>AED {aed(plan.advance_invoiced)}</dd></div>
        <div><dt>Milestones invoiced</dt><dd>AED {aed(plan.milestone_invoiced)}</dd></div>
        <div><dt>Left to bill</dt><dd><b>AED {aed(plan.remaining)}</b></dd></div>
      </dl>
      {plan.final_issued && <p className="muted small">The final invoice has been issued.</p>}
    </section>
  );
}

function AcceptDialog({ d, onClose, onDone }: { d: DocDetail; onClose: () => void; onDone: (t: string) => void }) {
  const { user } = useShell();
  const [v, setV] = useState({ name: d.client_name || "", on: dubaiToday(), note: "", project: false, pname: d.title || "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  async function go() {
    setBusy(true);
    setError("");
    try {
      await bill(`/quotations/${d.id}/accept`, user, "POST", { accepted_by_name: v.name, accepted_on: v.on, note: v.note, create_project: v.project, project_name: v.pname }, key.current);
      onDone("Quotation accepted." + (v.project ? " Project created." : ""));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={`Accept ${d.number}`} onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <p className="wide muted">Records the client's acceptance. A lead becomes a client; no accounting is posted until an invoice is issued.</p>
        <Field label="Accepted by" required><input value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} minLength={2} required /></Field>
        <Field label="Accepted on" required><input type="date" value={v.on} max={dubaiToday()} onChange={(e) => setV({ ...v, on: e.target.value })} required /></Field>
        <Field label="Note" wide><input value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} maxLength={500} /></Field>
        <label className="check wide"><input type="checkbox" checked={v.project} onChange={(e) => setV({ ...v, project: e.target.checked })} /> Create a project for this client</label>
        {v.project && <Field label="Project name" wide><input value={v.pname} onChange={(e) => setV({ ...v, pname: e.target.value })} maxLength={180} /></Field>}
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Mark accepted"}</button>
        </div>
      </form>
    </Modal>
  );
}

/* ------------------------------------------------------------------ line editor */

function LinesEditor({ lines, setLines }: { lines: LineDraft[]; setLines: (l: LineDraft[]) => void }) {
  const set = (i: number, k: keyof LineDraft, value: string) => setLines(lines.map((l, j) => (j === i ? { ...l, [k]: value } : l)));
  return (
    <fieldset className="lines wide">
      <legend>Services</legend>
      {lines.map((l, i) => (
        <div className="line-card" key={i}>
          <Field label={`Service ${i + 1}`} required wide><input value={l.title} onChange={(e) => set(i, "title", e.target.value)} maxLength={180} /></Field>
          <Field label="Description" wide><textarea rows={2} value={l.description} onChange={(e) => set(i, "description", e.target.value)} maxLength={2000} /></Field>
          <Field label="Quantity"><input inputMode="decimal" value={l.quantity} onChange={(e) => set(i, "quantity", e.target.value)} /></Field>
          <Field label="Rate (AED)"><input inputMode="decimal" placeholder="0.00" value={l.rate} onChange={(e) => set(i, "rate", e.target.value)} /></Field>
          <Field label="Discount">
            <select value={l.discount_kind} onChange={(e) => set(i, "discount_kind", e.target.value)}>
              {discounts.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
            </select>
          </Field>
          {(l.discount_kind === "percent" || l.discount_kind === "fixed") && (
            <Field label={l.discount_kind === "percent" ? "Discount %" : "Discount (AED)"}><input inputMode="decimal" value={l.discount_value} onChange={(e) => set(i, "discount_value", e.target.value)} /></Field>
          )}
          {lines.length > 1 && <button type="button" className="btn ghost" onClick={() => setLines(lines.filter((_, j) => j !== i))}><Trash2 size={14} aria-hidden /> Remove service {i + 1}</button>}
        </div>
      ))}
      <button type="button" className="btn" onClick={() => setLines([...lines, blankLine()])}><Plus size={15} aria-hidden /> Add service</button>
    </fieldset>
  );
}

const lineBody = (l: LineDraft) => ({
  title: l.title,
  description: l.description,
  quantity: l.quantity || "1",
  rate: cleanAmount(l.rate || "0") || "0",
  discount_kind: l.discount_kind,
  discount_value: l.discount_kind === "percent" || l.discount_kind === "fixed" ? cleanAmount(l.discount_value || "0") || "0" : "0",
});

/* ------------------------------------------------------------------ editor with live preview */

function Editor({ kind, editId, presetParent, presetType, onClose, onSaved }: { kind: "quotation" | "invoice"; editId?: number; presetParent?: number; presetType?: string; onClose: () => void; onSaved: (id: number, text: string) => void }) {
  const { user } = useShell();
  const clients = useOptions("/crm/clients?size=100", user);
  const leads = useOptions("/crm/leads?size=100", user);
  const projects = useOptions("/projects?size=100", user);
  const [accepted, setAccepted] = useState<DocRow[]>([]);
  const [v, setV] = useState({ client_id: "", lead_id: "", project_id: "", parent_id: presetParent ? String(presetParent) : "", inv_type: presetType || "advance", title: "", reference: "", due_date: "", notes: "", terms: "", advance_apply: "" });
  const [lines, setLines] = useState<LineDraft[]>([blankLine()]);
  const [version, setVersion] = useState<number>();
  const [loaded, setLoaded] = useState(!editId);
  const [plan, setPlan] = useState<Plan>();
  const [credit, setCredit] = useState("0");
  const [preview, setPreview] = useState("");
  const [previewError, setPreviewError] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const set = (k: string, value: string) => setV((x) => ({ ...x, [k]: value }));

  useEffect(() => {
    if (kind !== "invoice") return;
    bill<{ items: DocRow[] }>("/documents?kind=quotation&status=accepted&size=100", user).then((r) => setAccepted(r.items)).catch(() => setAccepted([]));
  }, [kind, user]);

  // Editing an existing draft.
  useEffect(() => {
    if (!editId) return;
    bill<DocDetail>("/documents/" + editId, user)
      .then((d) => {
        setV({
          client_id: d.client_id ? String(d.client_id) : "", lead_id: (d as Row).lead_id ? String((d as Row).lead_id) : "", project_id: d.project_id ? String(d.project_id) : "",
          parent_id: d.parent_id ? String(d.parent_id) : "", inv_type: d.inv_type || "advance", title: d.title, reference: d.reference, due_date: d.due_date || "", notes: d.notes,
          terms: d.terms, advance_apply: Number(d.advance_applied) > 0 ? d.advance_applied : "",
        });
        setLines(d.lines.map((l) => ({ title: l.title, description: l.description, quantity: l.quantity, rate: l.rate, discount_kind: l.discount_kind, discount_value: l.discount_value })));
        setVersion(d.version);
        setLoaded(true);
      })
      .catch((e) => setError((e as Error).message));
  }, [editId, user]);

  // Choosing a quotation prefills client, project and (for a final invoice) its services.
  useEffect(() => {
    if (kind !== "invoice" || !v.parent_id || editId) return;
    bill<DocDetail>("/documents/" + v.parent_id, user)
      .then((q) => {
        setV((x) => ({ ...x, client_id: q.client_id ? String(q.client_id) : x.client_id, project_id: q.project_id ? String(q.project_id) : x.project_id, title: x.title || q.title }));
        setPlan(q.plan);
        if (v.inv_type === "final") setLines(q.lines.map((l) => ({ title: l.title, description: l.description, quantity: l.quantity, rate: l.rate, discount_kind: l.discount_kind, discount_value: l.discount_value })));
      })
      .catch(() => undefined);
  }, [kind, v.parent_id, v.inv_type, user, editId]);
  useEffect(() => {
    if (kind !== "invoice" || !v.client_id) return setCredit("0");
    bill<{ advance: string }>(`/customers/${v.client_id}/advance`, user).then((r) => setCredit(r.advance)).catch(() => setCredit("0"));
  }, [kind, v.client_id, user]);

  const body = useMemo(() => {
    const b: Record<string, unknown> = {
      client_id: v.client_id ? Number(v.client_id) : null,
      project_id: v.project_id ? Number(v.project_id) : null,
      title: v.title,
      reference: v.reference,
      due_date: v.due_date || null,
      notes: v.notes,
      lines: lines.map(lineBody),
    };
    if (v.terms.trim()) b.terms = v.terms.split("\n").map((t) => t.trim()).filter(Boolean);
    if (kind === "quotation") b.lead_id = v.lead_id ? Number(v.lead_id) : null;
    else {
      b.parent_id = v.parent_id ? Number(v.parent_id) : null;
      b.inv_type = v.inv_type;
      if (v.advance_apply && validAmount(v.advance_apply)) b.advance_apply = cleanAmount(v.advance_apply);
    }
    return b;
  }, [v, lines, kind]);

  // Debounced live preview from the server's own renderer, so what is shown is what is issued.
  useEffect(() => {
    if (!loaded) return;
    const ready = lines.every((l) => l.title.trim() && validAmount(l.rate || "0") || (l.discount_kind === "complimentary" && l.title.trim() && /^\d+(\.\d{1,2})?$/.test(l.rate || "0")));
    if (!ready) return;
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      try {
        const r = await fetch(`/api/erp/v1/billing/preview/${kind}`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": user.csrf },
          body: JSON.stringify(body),
          signal: ctrl.signal,
        });
        if (r.ok) {
          setPreview(await r.text());
          setPreviewError("");
        } else {
          const d = await r.json().catch(() => ({}));
          setPreviewError(typeof d.detail === "string" ? d.detail : "Complete the highlighted details to see the preview.");
        }
      } catch {
        /* aborted */
      }
    }, 600);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [body, kind, user, loaded, lines]);

  async function save() {
    setError("");
    if (!v.client_id && !(kind === "quotation" && v.lead_id)) return setError(kind === "quotation" ? "Choose a client or a lead." : "Choose the client to invoice.");
    if (lines.some((l) => !l.title.trim())) return setError("Every service needs a title.");
    setBusy(true);
    try {
      const route = kind === "quotation" ? "quotations" : "invoices";
      if (editId) {
        await bill(`/${route}/${editId}`, user, "PUT", { ...body, version });
        onSaved(editId, "Draft saved.");
      } else {
        const r = await bill<{ id: number }>(`/${route}`, user, "POST", body, key.current);
        onSaved(r.id, "Draft saved. Issue it when it is ready.");
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={(editId ? "Edit " : "New ") + kind} onClose={onClose} busy={busy} wide>
      {!loaded ? (
        <Skeleton className="list" />
      ) : (
        <div className="doc-split editor">
          <form className="form-grid" onSubmit={(e) => { e.preventDefault(); save(); }}>
            {kind === "invoice" && (
              <>
                <Field label="Quotation" hint="Link an accepted quotation to bill against it.">
                  <select value={v.parent_id} onChange={(e) => set("parent_id", e.target.value)}>
                    <option value="">No quotation (standalone)</option>
                    {accepted.map((q) => <option key={q.id} value={q.id}>{q.number} · {q.client_name}</option>)}
                  </select>
                </Field>
                <Field label="Invoice type" required>
                  <select value={v.inv_type} onChange={(e) => set("inv_type", e.target.value)}>
                    <option value="advance">Advance (customer advance, not revenue)</option>
                    <option value="milestone">Milestone</option>
                    <option value="final">Final</option>
                  </select>
                </Field>
                {plan && <p className="wide muted small">Quotation AED {aed(plan.quotation_total)} · left to bill AED {aed(plan.remaining)} · advance available AED {aed(plan.advance_unapplied)}</p>}
              </>
            )}
            <Field label="Client" required={kind === "invoice"}>
              <select value={v.client_id} onChange={(e) => set("client_id", e.target.value)}>
                <option value="">{kind === "quotation" ? "Choose client…" : "Choose…"}</option>
                {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </Field>
            {kind === "quotation" && (
              <Field label="Or lead" hint="A lead becomes a client when the quotation is accepted.">
                <select value={v.lead_id} onChange={(e) => set("lead_id", e.target.value)}>
                  <option value="">None</option>
                  {leads.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </Field>
            )}
            <Field label="Project">
              <select value={v.project_id} onChange={(e) => set("project_id", e.target.value)}>
                <option value="">No project</option>
                {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
            <Field label="Subject"><input value={v.title} onChange={(e) => set("title", e.target.value)} maxLength={180} /></Field>
            <Field label="Client reference"><input value={v.reference} onChange={(e) => set("reference", e.target.value)} maxLength={80} /></Field>
            <Field label={kind === "quotation" ? "Valid until" : "Due date"}><input type="date" value={v.due_date} onChange={(e) => set("due_date", e.target.value)} /></Field>
            <LinesEditor lines={lines} setLines={setLines} />
            {kind === "invoice" && v.inv_type !== "advance" && Number(credit) > 0 && (
              <Field label="Apply customer advance (AED)" hint={`Available: AED ${aed(credit)}`}>
                <input inputMode="decimal" value={v.advance_apply} onChange={(e) => set("advance_apply", e.target.value)} />
              </Field>
            )}
            <Field label="Notes" wide><textarea rows={2} value={v.notes} onChange={(e) => set("notes", e.target.value)} maxLength={2000} /></Field>
            <Field label="Terms" wide hint="One term per line. Leave empty to use the company defaults."><textarea rows={3} value={v.terms} onChange={(e) => set("terms", e.target.value)} /></Field>
            {error && <p className="form-error wide" role="alert">{error}</p>}
            <div className="form-actions wide">
              <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
              <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Save draft"}</button>
            </div>
          </form>
          <div className="preview-pane">
            {previewError && <p className="muted small" role="status">{previewError}</p>}
            {preview ? <DocFrame title="Live document preview" srcDoc={preview} /> : <Empty title="Live preview" text="Fill in the services and the document appears here exactly as it will print." />}
          </div>
        </div>
      )}
    </Modal>
  );
}

/* ------------------------------------------------------------------ payments and credits */

function PaymentDialog({ presetInvoice, onClose, onSaved }: { presetInvoice?: number; onClose: () => void; onSaved: (t: string) => void }) {
  const { user } = useShell();
  const clients = useOptions("/crm/clients?size=100", user);
  const [accounts, setAccounts] = useState<{ id: number; name: string; control: string; active: boolean }[]>([]);
  const [clientId, setClientId] = useState("");
  const [open, setOpen] = useState<DocRow[]>([]);
  const [alloc, setAlloc] = useState<Record<number, string>>({});
  const [v, setV] = useState({ date: dubaiToday(), amount: "", cash: "", method: "bank", reference: "", note: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  useEffect(() => {
    fin<{ id: number; name: string; control: string; active: boolean }[]>("/accounts", user)
      .then((a) => {
        const cash = a.filter((x) => (x.control === "cash" || x.control === "bank") && x.active);
        setAccounts(cash);
        const bank = cash.find((x) => x.control === "bank") || cash[0];
        if (bank) setV((x) => (x.cash ? x : { ...x, cash: String(bank.id) }));
      })
      .catch(() => setAccounts([]));
  }, [user]);
  useEffect(() => {
    if (!presetInvoice) return;
    bill<DocDetail>("/documents/" + presetInvoice, user)
      .then((d) => {
        if (d.client_id) setClientId(String(d.client_id));
        setAlloc({ [d.id]: d.balance || "" });
        setV((x) => ({ ...x, amount: d.balance || "" }));
      })
      .catch(() => undefined);
  }, [presetInvoice, user]);
  useEffect(() => {
    if (!clientId) return setOpen([]);
    bill<{ items: DocRow[] }>(`/documents?kind=invoice&client_id=${clientId}&size=200`, user)
      .then((r) => setOpen(r.items.filter((i) => ["issued", "partial", "overdue"].includes(i.status_effective))))
      .catch(() => setOpen([]));
  }, [clientId, user]);
  const allocated = Object.values(alloc).reduce((a, x) => a + (validAmount(x || "0.00") ? Number(cleanAmount(x)) : 0), 0);
  const excess = validAmount(v.amount) ? Number(cleanAmount(v.amount)) - allocated : 0;
  async function save() {
    setError("");
    if (!clientId) return setError("Choose the customer.");
    if (!validAmount(v.amount)) return setError("Enter the amount received.");
    if (!v.cash) return setError("Choose the account the money was received into.");
    if (excess < -0.004) return setError("Allocations exceed the amount received.");
    setBusy(true);
    try {
      const r = await bill<{ number: string; receipt?: string }>("/payments", user, "POST", {
        client_id: Number(clientId), date: v.date, amount: cleanAmount(v.amount), cash_account_id: Number(v.cash), method: v.method, reference: v.reference, note: v.note,
        allocations: Object.entries(alloc).filter(([, a]) => validAmount(a || "0")).map(([id, a]) => ({ document_id: Number(id), amount: cleanAmount(a) })),
      }, key.current);
      onSaved(`Payment ${r.number} recorded.` + (excess > 0.004 ? ` AED ${aed(excess)} held as customer advance.` : ""));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title="Record customer payment" onClose={onClose} busy={busy} wide>
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <Field label="Customer" required>
          <select value={clientId} onChange={(e) => { setClientId(e.target.value); setAlloc({}); }}>
            <option value="">Choose…</option>
            {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        </Field>
        <Field label="Received into" required>
          <select value={v.cash} onChange={(e) => setV({ ...v, cash: e.target.value })} required>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </Field>
        <Field label="Date received" required><input type="date" value={v.date} max={dubaiToday()} onChange={(e) => setV({ ...v, date: e.target.value })} required /></Field>
        <Field label="Amount received (AED)" required><input inputMode="decimal" placeholder="0.00" value={v.amount} onChange={(e) => setV({ ...v, amount: e.target.value })} required /></Field>
        <Field label="Method">
          <select value={v.method} onChange={(e) => setV({ ...v, method: e.target.value })}>
            {["bank", "cash", "card", "cheque", "other"].map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </Field>
        <Field label="Reference"><input value={v.reference} onChange={(e) => setV({ ...v, reference: e.target.value })} maxLength={80} /></Field>
        <fieldset className="wide alloc">
          <legend>Apply to invoices</legend>
          {!clientId ? <p className="muted small">Choose a customer to list their open invoices.</p> : !open.length ? <p className="muted small">No open invoices. The full amount will be held as a customer advance.</p> : (
            <table className="data">
              <thead><tr><th>Invoice</th><th className="num">Balance</th><th className="num">Apply (AED)</th></tr></thead>
              <tbody>
                {open.map((i) => (
                  <tr key={i.id}>
                    <td>{i.number}<small className="muted block-sm">Due {i.due_date ? dubaiDate(i.due_date) : "—"}</small></td>
                    <td className="num">{aed(i.balance)}</td>
                    <td className="num"><input aria-label={`Apply to ${i.number}`} inputMode="decimal" value={alloc[i.id] || ""} onChange={(e) => setAlloc({ ...alloc, [i.id]: e.target.value })} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {validAmount(v.amount) && excess > 0.004 && <p className="muted small">AED {aed(excess)} not applied will be held as a customer advance.</p>}
        </fieldset>
        <Field label="Note" wide><input value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} maxLength={500} /></Field>
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy || !v.cash}>{busy ? "Posting…" : "Record payment"}</button>
        </div>
      </form>
    </Modal>
  );
}

function CreditDialog({ d, onClose, onDone }: { d: DocDetail; onClose: () => void; onDone: (t: string) => void }) {
  const { user } = useShell();
  const [date, setDate] = useState(dubaiToday());
  const [reason, setReason] = useState("");
  const [lines, setLines] = useState<LineDraft[]>([blankLine()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  async function go() {
    setBusy(true);
    setError("");
    try {
      const r = await bill<{ number: string }>("/credit-notes", user, "POST", { invoice_id: d.id, date, reason, lines: lines.map(lineBody) }, key.current);
      onDone(`Credit note ${r.number} issued.`);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={`Credit note for ${d.number}`} onClose={onClose} busy={busy} wide>
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <p className="wide muted">Reduces revenue and the amount owed. Any amount beyond the invoice balance becomes a customer credit you can apply or refund.</p>
        <Field label="Date" required><input type="date" value={date} max={dubaiToday()} onChange={(e) => setDate(e.target.value)} required /></Field>
        <Field label="Reason" required><input value={reason} onChange={(e) => setReason(e.target.value)} minLength={3} maxLength={300} required /></Field>
        <LinesEditor lines={lines} setLines={setLines} />
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy}>{busy ? "Posting…" : "Issue credit note"}</button>
        </div>
      </form>
    </Modal>
  );
}

function CreditUseDialog({ d, mode, onClose, onDone }: { d: DocDetail; mode: "apply" | "refund"; onClose: () => void; onDone: (t: string) => void }) {
  const { user } = useShell();
  const [date, setDate] = useState(dubaiToday());
  const [amount, setAmount] = useState(d.unapplied || "");
  const [invoice, setInvoice] = useState("");
  const [cash, setCash] = useState("");
  const [open, setOpen] = useState<DocRow[]>([]);
  const [accounts, setAccounts] = useState<{ id: number; name: string; control: string; active: boolean }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  useEffect(() => {
    if (mode === "refund")
      fin<{ id: number; name: string; control: string; active: boolean }[]>("/accounts", user).then((a) => {
        const c = a.filter((x) => (x.control === "cash" || x.control === "bank") && x.active);
        setAccounts(c);
        setCash(String((c.find((x) => x.control === "bank") || c[0])?.id || ""));
      }).catch(() => undefined);
    else if (d.client_id)
      bill<{ items: DocRow[] }>(`/documents?kind=invoice&client_id=${d.client_id}&size=200`, user).then((r) => setOpen(r.items.filter((i) => ["issued", "partial", "overdue"].includes(i.status_effective)))).catch(() => undefined);
  }, [mode, d.client_id, user]);
  async function go() {
    setBusy(true);
    setError("");
    try {
      if (!validAmount(amount)) throw new Error("Enter an amount.");
      if (mode === "refund") await bill(`/credit-notes/${d.id}/refund`, user, "POST", { date, amount: cleanAmount(amount), cash_account_id: Number(cash) }, key.current);
      else await bill(`/credit-notes/${d.id}/apply`, user, "POST", { date, amount: cleanAmount(amount), invoice_id: Number(invoice) }, key.current);
      onDone(mode === "refund" ? "Credit refunded." : "Credit applied to the invoice.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={mode === "refund" ? "Refund customer credit" : "Apply credit to an invoice"} onClose={onClose} busy={busy}>
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <Field label="Date" required><input type="date" value={date} max={dubaiToday()} onChange={(e) => setDate(e.target.value)} required /></Field>
        <Field label="Amount (AED)" required hint={`Unapplied: AED ${aed(d.unapplied)}`}><input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} required /></Field>
        {mode === "apply" ? (
          <Field label="Invoice" required wide>
            <select value={invoice} onChange={(e) => setInvoice(e.target.value)} required>
              <option value="">Choose…</option>
              {open.map((i) => <option key={i.id} value={i.id}>{i.number} · balance AED {aed(i.balance)}</option>)}
            </select>
          </Field>
        ) : (
          <Field label="Paid from" required wide>
            <select value={cash} onChange={(e) => setCash(e.target.value)} required>
              {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
          </Field>
        )}
        {error && <p className="form-error wide" role="alert">{error}</p>}
        <div className="form-actions wide">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Cancel</button>
          <button className="btn primary" disabled={busy}>{busy ? "Posting…" : mode === "refund" ? "Refund" : "Apply credit"}</button>
        </div>
      </form>
    </Modal>
  );
}

export type { ReactNode };
