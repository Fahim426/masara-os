import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Search } from "lucide-react";
import { useShell } from "../shell/Shell";
import { Link } from "../shell/router";
import { Badge, Card, Empty, ErrorState, Skeleton } from "../components/ui/states";
import { dubaiDate } from "../crm/model";
import { hub } from "../billing/api";
import "../finance/finance.css";
import "../billing/billing.css";

type Item = {
  source: "billing" | "crm" | "project" | "finance";
  key: string;
  name: string;
  kind: string;
  parent: { label: string; href: string };
  download: string;
  open: string | null;
  date: string | null;
  size: number | null;
  by: string | null;
};
type Result = { items: Item[]; total: number; page: number; size: number; counts: Record<string, number> };

const SIZE = 25;
const sources: [string, string][] = [["", "All"], ["billing", "Quotes & invoices"], ["crm", "CRM"], ["project", "Projects"], ["finance", "Finance"]];
const bytes = (n: number | null) => (n == null ? "" : n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB");

/** One searchable index of every document and attachment. Each file still opens through its owner's permissions. */
export function Documents() {
  const { user } = useShell();
  const [source, setSource] = useState("");
  const [q, setQ] = useState("");
  const [needle, setNeedle] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Result>();
  const [error, setError] = useState("");
  useEffect(() => {
    const t = setTimeout(() => {
      setNeedle(q.trim());
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    setError("");
    const qs = new URLSearchParams({ page: String(page), size: String(SIZE) });
    if (source) qs.set("source", source);
    if (needle) qs.set("q", needle);
    if (start) qs.set("start", start);
    if (end) qs.set("end", end);
    hub<Result>("?" + qs, user)
      .then(setData)
      .catch((e) => setError((e as Error).message));
  }, [user, source, needle, start, end, page]);
  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / SIZE));
  return (
    <div className="page finance billing">
      <div className="page-head">
        <div>
          <h1>Documents</h1>
          <p>Every quotation, invoice, receipt, credit note and attachment in one place. Files open through the record they belong to.</p>
        </div>
        <Badge kind="live">Live</Badge>
      </div>
      <div className="toolbar">
        <span className="seg" role="group" aria-label="Source">
          {sources.map(([k, l]) => (
            <button key={k} aria-pressed={source === k} onClick={() => { setSource(k); setPage(1); }}>
              {l}
              {data && k ? ` (${data.counts[k] ?? 0})` : ""}
            </button>
          ))}
        </span>
        <label className="search-box">
          <Search size={15} aria-hidden />
          <input type="search" placeholder="Search name, client, project or uploader" aria-label="Search documents" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label className="field range-field">
          <span className="field-label">From</span>
          <input type="date" value={start} onChange={(e) => { setStart(e.target.value); setPage(1); }} />
        </label>
        <label className="field range-field">
          <span className="field-label">To</span>
          <input type="date" value={end} onChange={(e) => { setEnd(e.target.value); setPage(1); }} />
        </label>
      </div>
      <Card title="Documents" sub={data ? `${data.total} found` : ""} badge={<Badge kind="live">Live</Badge>} className="flush">
        {error ? (
          <ErrorState message={error} />
        ) : !data ? (
          <Skeleton className="list" />
        ) : !data.items.length ? (
          <Empty title="No documents found" text="Quotations, invoices and attachments appear here as they are created." />
        ) : (
          <div className="table-scroll">
            <table className="data docs-table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th className="hide-sm">Type</th>
                  <th>Belongs to</th>
                  <th className="hide-sm">Date</th>
                  <th className="num hide-sm">Size</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((d) => (
                  <tr key={d.key}>
                    <td data-label="Name">{d.open ? <Link href={d.open} className="textlink">{d.name}</Link> : d.name}</td>
                    <td className="hide-sm" data-label="Type">{d.kind}</td>
                    <td data-label="Belongs to"><Link href={d.parent.href} className="textlink">{d.parent.label}</Link></td>
                    <td className="hide-sm" data-label="Date">{d.date ? dubaiDate(d.date) : "—"}</td>
                    <td className="num hide-sm" data-label="Size">{bytes(d.size)}</td>
                    <td>
                      <a className="btn ghost" href={d.download} aria-label={`Download ${d.name}`} download>
                        <Download size={14} aria-hidden /> Download
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {data && data.total > SIZE && (
        <nav className="pager" aria-label="Pagination">
          <span>{data.total} records · page {page} of {pages}</span>
          <button className="icon-btn" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={18} /></button>
          <button className="icon-btn" aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}><ChevronRight size={18} /></button>
        </nav>
      )}
    </div>
  );
}
