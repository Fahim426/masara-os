import { useEffect, useId, useRef, useState } from "react";
import { Search, X } from "lucide-react";
import type { Row } from "../crm/model";

export type PickerSource = "clients" | "leads" | "projects" | "accepted-quotations";
const lists: Record<PickerSource, string> = { clients: "/crm/clients", leads: "/crm/leads", projects: "/projects", "accepted-quotations": "/billing/documents" };
const fixed: Partial<Record<PickerSource, string>> = { "accepted-quotations": "kind=quotation&status=accepted" };
const PAGE = 20;

const label = (r: Row) => String(r.name ?? r.number ?? r.title ?? r.id) + (r.client_name ? " · " + String(r.client_name) : "");

/**
 * Searchable, paginated record picker. Queries the server as you type and pages with "Load more",
 * so it works with any number of records. `value` is the record id as a string ("" for none).
 */
export function AsyncSelect({
  source,
  value,
  onChange,
  name,
  placeholder = "Search…",
  none = "None",
  params = "",
}: {
  source: PickerSource;
  value: string;
  onChange: (id: string, record?: Row) => void;
  name: string;
  placeholder?: string;
  none?: string;
  /** Extra query string, for example "member_id=3". */
  params?: string;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [needle, setNeedle] = useState("");
  const [items, setItems] = useState<Row[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [selected, setSelected] = useState("");
  const box = useRef<HTMLDivElement>(null);

  // The label of the current value (also when it was set from a stored record).
  useEffect(() => {
    if (!value) return setSelected("");
    let live = true;
    fetch(`/api/erp/v1${lists[source]}/${value}`)
      .then((r) => (r.ok ? r.json() : undefined))
      .then((r) => live && r && setSelected(label(r)))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [source, value]);
  useEffect(() => {
    const t = setTimeout(() => {
      setNeedle(q.trim());
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setBusy(true);
    setFailed(false);
    const qs = new URLSearchParams([fixed[source], params].filter(Boolean).join("&"));
    qs.set("page", String(page));
    qs.set("size", String(PAGE));
    if (needle) qs.set("q", needle);
    fetch(`/api/erp/v1${lists[source]}?${qs}`)
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then((r: { items: Row[]; total: number }) => {
        if (!live) return;
        setItems((old) => (page === 1 ? r.items : [...old, ...r.items]));
        setTotal(r.total);
      })
      .catch(() => live && setFailed(true))
      .finally(() => live && setBusy(false));
    return () => {
      live = false;
    };
  }, [open, source, needle, page, params]);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const pick = (r?: Row) => {
    onChange(r ? String(r.id) : "", r);
    setSelected(r ? label(r) : "");
    setOpen(false);
    setQ("");
  };
  return (
    <div className="picker" ref={box}>
      <div className="picker-field">
        <Search size={15} aria-hidden />
        <input
          role="combobox"
          aria-label={name}
          aria-expanded={open}
          aria-controls={id}
          aria-autocomplete="list"
          autoComplete="off"
          placeholder={value && selected ? selected : placeholder}
          value={open ? q : value ? selected : ""}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setOpen(true);
            setQ(e.target.value);
          }}
          onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        />
        {value && (
          <button type="button" className="icon-btn" aria-label={`Clear ${name}`} onClick={() => pick()}>
            <X size={14} />
          </button>
        )}
      </div>
      {open && (
        <ul id={id} role="listbox" aria-label={`${name} results`} className="picker-list">
          <li role="option" aria-selected={!value} onMouseDown={(e) => e.preventDefault()} onClick={() => pick()}>
            <em>{none}</em>
          </li>
          {items.map((r) => (
            <li key={r.id} role="option" aria-selected={String(r.id) === value} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(r)}>
              {label(r)}
            </li>
          ))}
          {busy && <li className="picker-note">Searching…</li>}
          {failed && <li className="picker-note">Search failed. Retry by typing again.</li>}
          {!busy && !failed && !items.length && <li className="picker-note">No matches</li>}
          {!busy && items.length < total && (
            <li className="picker-more">
              <button type="button" className="btn ghost" onMouseDown={(e) => e.preventDefault()} onClick={() => setPage((p) => p + 1)}>
                Load more ({total - items.length} left)
              </button>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
