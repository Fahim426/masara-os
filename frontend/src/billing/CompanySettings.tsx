import { useEffect, useState } from "react";
import { useShell } from "../shell/Shell";
import { Badge, Card, ErrorState, Skeleton } from "../components/ui/states";
import { Field } from "../finance/Forms";
import { bill, type Profile } from "./api";
import "../finance/finance.css";

const text: [string, string, number?][] = [
  ["legal_name", "Legal name", 180], ["trade_name", "Trading name", 180], ["tagline", "Tagline", 180], ["address", "Address", 500], ["city", "City", 100], ["country", "Country", 100],
  ["phone", "Phone", 60], ["email", "Email", 180], ["website", "Website", 180], ["tax_number", "Tax registration number (leave empty while VAT is disabled)", 60],
];
const bank: [string, string][] = [
  ["bank_account_name", "Account name"], ["bank_name", "Bank"], ["bank_account_no", "Account number"], ["bank_iban", "IBAN"], ["bank_swift", "SWIFT / BIC"], ["bank_routing", "Routing code"],
];
const prefixes: [string, string][] = [["quote_prefix", "Quotation prefix"], ["invoice_prefix", "Invoice prefix"], ["receipt_prefix", "Receipt prefix"], ["credit_prefix", "Credit note prefix"]];

/** Company profile and document settings. Only the finance founder edits; every founder can read. */
export function CompanySettings() {
  const { user } = useShell();
  const [p, setP] = useState<Profile>();
  const [v, setV] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const seat = user.canWriteFinance;
  useEffect(() => {
    bill<Profile>("/profile", user)
      .then((r) => {
        setP(r);
        setV(Object.fromEntries(Object.entries(r).filter(([k]) => !["warnings", "version", "updated_at", "updated_by", "id"].includes(k)).map(([k, x]) => [k, String(x ?? "")])));
      })
      .catch((e) => setError((e as Error).message));
  }, [user]);
  const set = (k: string, x: string) => setV((o) => ({ ...o, [k]: x }));
  async function save() {
    setBusy(true);
    setMsg("");
    setError("");
    try {
      const body = { ...v, quote_valid_days: Number(v.quote_valid_days), payment_terms_days: Number(v.payment_terms_days), cutover_date: v.cutover_date || null, version: p!.version };
      await bill("/profile", user, "PUT", body);
      setMsg("Company profile saved. Documents issued earlier keep the details they were issued with.");
      const r = await bill<Profile>("/profile", user);
      setP(r);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (error && !p) return <ErrorState message={error} />;
  if (!p) return <Skeleton className="list" />;
  return (
    <Card title="Company and document settings" sub="Used on quotations, invoices, receipts and credit notes" badge={<Badge kind="live">Live</Badge>}>
      {p.warnings.length > 0 && <ul className="plan-list" aria-label="Missing details">{p.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <form className="form-grid" onSubmit={(e) => { e.preventDefault(); if (seat) save(); }}>
        <fieldset className="wide form-grid" disabled={!seat || busy}>
          <legend>Company</legend>
          {text.map(([k, l, max]) => (
            <Field key={k} label={l} wide={k === "address"}><input value={v[k] || ""} maxLength={max} onChange={(e) => set(k, e.target.value)} /></Field>
          ))}
        </fieldset>
        <fieldset className="wide form-grid" disabled={!seat || busy}>
          <legend>Bank details</legend>
          {bank.map(([k, l]) => <Field key={k} label={l}><input value={v[k] || ""} onChange={(e) => set(k, e.target.value)} /></Field>)}
        </fieldset>
        <fieldset className="wide form-grid" disabled={!seat || busy}>
          <legend>Numbering and terms</legend>
          {prefixes.map(([k, l]) => <Field key={k} label={l} hint="Capital letters, digits and hyphens"><input value={v[k] || ""} pattern="[A-Z0-9-]{2,20}" onChange={(e) => set(k, e.target.value.toUpperCase())} /></Field>)}
          <Field label="Quotation validity (days)"><input type="number" min={1} max={365} value={v.quote_valid_days || ""} onChange={(e) => set("quote_valid_days", e.target.value)} /></Field>
          <Field label="Payment terms (days)"><input type="number" min={0} max={365} value={v.payment_terms_days || ""} onChange={(e) => set("payment_terms_days", e.target.value)} /></Field>
          <Field label="Quotation terms" wide hint="One term per line"><textarea rows={4} value={v.quote_terms || ""} onChange={(e) => set("quote_terms", e.target.value)} /></Field>
          <Field label="Invoice terms" wide hint="One term per line"><textarea rows={4} value={v.invoice_terms || ""} onChange={(e) => set("invoice_terms", e.target.value)} /></Field>
          <Field label="Footer text" wide><input value={v.footer_text || ""} onChange={(e) => set("footer_text", e.target.value)} maxLength={200} /></Field>
        </fieldset>
        <fieldset className="wide form-grid" disabled={!seat || busy}>
          <legend>Statutory readiness</legend>
          <Field label="Approved tax policy reference" wide hint="The reference of the tax policy your accountant approved (for example the advisor memo). Production invoicing stays blocked until it is recorded.">
            <input value={v.tax_policy_ref || ""} maxLength={200} onChange={(e) => set("tax_policy_ref", e.target.value)} />
          </Field>
          <Field label="Cutover date" hint="First business date recorded in Masara OS. Invoices cannot be dated earlier in production.">
            <input type="date" value={v.cutover_date || ""} onChange={(e) => set("cutover_date", e.target.value)} />
          </Field>
        </fieldset>
        {error && <p className="form-error wide" role="alert">{error}</p>}
        {msg && <p className="wide ok-text" role="status">{msg}</p>}
        <div className="form-actions wide">
          {seat ? <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Save settings"}</button> : <span className="muted small">Only the finance founder can change company details.</span>}
        </div>
      </form>
    </Card>
  );
}
