import { useEffect, useRef, useState, type FormEvent } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { Button } from "../components/ui/button";
import type { User } from "../data";
import {
  CrmError,
  request,
  recordLink,
  text,
  priorities,
  stages,
  type Row,
  type Summary,
  type List,
} from "./model";

export type Action =
  | "Edit enquiry"
  | "Edit meeting"
  | "Link client"
  | "New lead"
  | "Edit lead"
  | "Move stage"
  | "Convert lead"
  | "Archive lead"
  | "New client"
  | "Edit client"
  | "Add contact"
  | "New enquiry"
  | "Record meeting"
  | "Schedule follow-up"
  | "Log communication"
  | "Attach file";
type Field = [string, string, string?, string[]?];
const leadFields: Field[] = [
  ["name", "Company or individual", "required"],
  ["owner_id", "Assigned founder", "owner"],
  ["value", "Opportunity value (AED)", "money"],
  ["priority", "Priority", "select", priorities],
  ["requirement", "Service requirement", "area"],
  ["source", "Lead source"],
  ["contact", "Contact person"],
  ["email", "Email", "email"],
  ["phone", "Phone with country code", "tel"],
  ["website", "Website"],
  ["country", "Country"],
  ["location", "City or location"],
  ["expected_close", "Expected closing date", "date"],
  ["next_followup", "Next follow-up", "date"],
  ["notes", "Notes", "area"],
];
const clientFields: Field[] = [
  ["name", "Client name", "required"],
  ["kind", "Client type", "select", ["Company", "Individual"]],
  ["status", "Client status", "select", ["Active", "Inactive"]],
  ["email", "Email", "email"],
  ["phone", "Phone with country code", "tel"],
  ["website", "Website"],
  ["country", "Country"],
  ["address", "Company address", "area"],
  ["billing", "Billing details", "area"],
  ["notes", "Notes", "area"],
];
const enquiryFields: Field[] = [
  ["requirement", "Service requirement", "required"],
  ["source", "Enquiry source"],
  ["budget", "Budget estimate (AED)", "money"],
  ["owner_id", "Assigned founder", "owner"],
  ["priority", "Priority", "select", priorities],
  ["status", "Enquiry status", "select", ["New", "In progress", "Closed"]],
  ["followup_date", "Follow-up date", "date"],
  ["notes", "Communication notes", "area"],
];
const meetingFields: Field[] = [
  ["at", "Meeting time (Dubai)", "datetime-local"],
  ["participants", "Participants"],
  ["summary", "Discussion summary", "required"],
  ["decisions", "Decisions", "area"],
  ["actions", "Action items", "area"],
  ["owner_id", "Action owner", "owner"],
  ["deadline", "Action deadline", "date"],
];
const fields: Record<Action, Field[]> = {
  "New lead": leadFields,
  "Edit lead": leadFields,
  "Move stage": [
    ["stage", "Sales stage", "select", stages.filter((s) => s !== "Won")],
    ["lost_reason", "Lost reason", "area"],
  ],
  "Convert lead": [
    ["client_id", "Existing client", "client"],
    ["kind", "New client type", "select", ["Company", "Individual"]],
  ],
  "Link client": [["client_id", "Existing client", "client"]],
  "Archive lead": [],
  "New client": clientFields,
  "Edit client": clientFields,
  "Add contact": [
    ["name", "Contact name", "required"],
    ["title", "Job title"],
    ["email", "Email", "email"],
    ["phone", "Phone with country code", "tel"],
    ["primary", "Primary contact", "check"],
  ],
  "New enquiry": enquiryFields,
  "Edit enquiry": enquiryFields,
  "Record meeting": meetingFields,
  "Edit meeting": meetingFields,
  "Schedule follow-up": [
    ["subject", "Follow-up subject", "required"],
    ["due", "Due date", "date"],
    ["owner_id", "Assigned founder", "owner"],
  ],
  "Log communication": [["summary", "Communication note", "required"]],
  "Attach file": [
    ["file", "Attachment (TXT, PDF, PNG or JPEG, up to 1 MiB)", "file"],
  ],
};
export function Editor({
  action,
  row,
  parentKind,
  user,
  stats,
  onClose,
  onSaved,
  stage,
}: {
  action: Action;
  row?: Row;
  parentKind?: string;
  user: User;
  stats: Summary;
  stage?: string;
  onClose: () => void;
  onSaved: (result: Row) => void;
}) {
  const editing = [
    "Edit lead",
    "Move stage",
    "Edit client",
    "Edit enquiry",
    "Edit meeting",
    "Link client",
  ].includes(action);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      fields[action].map(([k, , type, choices]) => [
        k,
        (k === "stage" && stage) ||
          (k === "at" && row?.at
            ? new Date(new Date(String(row.at)).getTime() + 4 * 3600000)
                .toISOString()
                .slice(0, 16)
            : "") ||
          (editing || (action === "Convert lead" && k === "client_id")
            ? text(row, k==="next_followup"?"lead_followup":k)
            : "") ||
          (type === "owner"
            ? String(user.id)
            : k === "priority"
              ? "Normal"
              : k === "source"
                ? "Direct"
                : choices?.[0] || ""),
      ]),
    ),
  );
  const [hints, setHints] = useState<Row[]>([]);
  const [matches, setMatches] = useState<Row[]>([]),
    [reason, setReason] = useState(""),
    [clientQuery, setClientQuery] = useState(""),
    [clients, setClients] = useState<Row[]>([]),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [file, setFile] = useState<File>();
  const idKey = useRef(crypto.randomUUID());
  useEffect(() => {
    let active = true;
    const timeout = setTimeout(async () => {
      try {
        if (action === "New lead" && values.name) {
          const q = new URLSearchParams(
            Object.fromEntries(
              ["name", "email", "phone", "website"].map((k) => [
                k,
                values[k] || "",
              ]),
            ),
          );
          const r = await request<{ items: Row[]; clients?: Row[] }>(
            "duplicates?" + q,
            user,
          );
          if (active) {
            setMatches(r.items);
            setHints(r.clients || []);
          }
        } else if (
          ["Convert lead", "Link client", "Edit enquiry"].includes(action) ||
          (action === "New enquiry" && !row)
        ) {
          const r = await request<List>(
            "clients?size=100&q=" + encodeURIComponent(clientQuery),
            user,
          );
          if (active) setClients(r.items);
        }
      } catch (e) {
        if (active) setError((e as Error).message);
      }
    }, 220);
    return () => {
      active = false;
      clearTimeout(timeout);
    };
  }, [
    action,
    user,
    values.name,
    values.email,
    values.phone,
    values.website,
    clientQuery,
    row,
  ]);
  const set = (k: string, v: string) =>
    setValues((old) => ({ ...old, [k]: v }));
  function input([k, label, type, choices]: Field) {
    const common = {
      "aria-label": label,
      value: values[k] || "",
      onChange: (e: { target: { value: string } }) => set(k, e.target.value),
      required:
        (action === "Link client" && k === "client_id") ||
        type === "required" ||
        ["at", "due"].includes(k) ||
        (k === "lost_reason" && values.stage === "Lost"),
    };
    const hint =
      type === "tel"
        ? "Include the country code, e.g. +971 50 123 4567"
        : k === "value" || k === "budget"
          ? "Estimate only. Never counted as revenue."
          : "";
    return (
      <label
        key={k}
        className={
          "field" +
          (type === "area" ? " wide" : "") +
          (type === "check" ? " check" : "")
        }
      >
        <span className="field-label">
          {label}
          {common.required && <em aria-hidden> *</em>}
        </span>
        {type === "owner" ? (
          <select {...common}>
            {stats.founders.map((f) => (
              <option key={f.id} value={f.id}>
                {f.name}
              </option>
            ))}
          </select>
        ) : type === "client" ? (
          <>
            <input
              aria-label="Find client"
              placeholder="Search clients"
              value={clientQuery}
              onChange={(e) => setClientQuery(e.target.value)}
            />
            <select {...common}>
              <option value="">
                {action === "Convert lead"
                  ? "Create client from lead"
                  : "No existing client"}
              </option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {text(c, "name")}
                </option>
              ))}
            </select>
          </>
        ) : type === "select" ? (
          <select {...common}>
            {choices?.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        ) : type === "area" ? (
          <textarea rows={2} {...common} />
        ) : type === "file" ? (
          <input
            type="file"
            required
            accept=".txt,.pdf,.png,.jpg,.jpeg"
            onChange={(e) => setFile(e.target.files?.[0])}
          />
        ) : type === "check" ? (
          <input
            type="checkbox"
            checked={values[k] === "true"}
            onChange={(e) => set(k, String(e.target.checked))}
          />
        ) : (
          <input
            {...common}
            type={
              type === "money"
                ? "number"
                : ["email", "tel", "date", "datetime-local"].includes(
                      type || "",
                    )
                  ? type
                  : "text"
            }
            step={type === "money" ? ".01" : undefined}
            min={type === "money" ? "0" : undefined}
          />
        )}
        {hint && <small className="field-hint">{hint}</small>}
      </label>
    );
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const body: Record<string, unknown> = {};
      for (const [k, v] of Object.entries(values)) {
        if (k === "file") continue;
        if (
          action === "Edit lead" &&
          k === "next_followup" &&
          v === text(row, "lead_followup")
        )
          continue;
        body[k] = k.endsWith("_id")
          ? v
            ? Number(v)
            : null
          : k === "primary"
            ? v === "true"
            : k === "at"
              ? v + ":00+04:00"
              : [
                    "due",
                    "deadline",
                    "followup_date",
                    "expected_close",
                    "next_followup",
                    "value",
                    "budget",
                  ].includes(k)
                ? v || null
                : v;
      }
      const parent = row && parentKind ? { [parentKind + "_id"]: row.id } : {};
      let path = "",
        method = "POST";
      switch (action) {
        case "New lead":
          path = "leads";
          body.duplicate_reason = reason;
          break;
        case "Link client":
        case "Move stage":
        case "Edit lead":
        case "Archive lead":
          path = "leads/" + row!.id;
          method = "PATCH";
          body.version = row!.version;
          if (action === "Archive lead") body.archived = true;
          break;
        case "Convert lead":
          path = "leads/" + row!.id + "/convert";
          body.version = row!.version;
          break;
        case "New client":
          path = "clients";
          break;
        case "Edit client":
          path = "clients/" + row!.id;
          method = "PATCH";
          body.version = row!.version;
          break;
        case "Add contact":
          path = "clients/" + row!.id + "/contacts";
          break;
        case "Edit enquiry":
        case "Edit meeting":
          path =
            (action === "Edit enquiry" ? "enquiries/" : "meetings/") + row!.id;
          method = "PATCH";
          body.lead_id = row!.lead_id;
          body.client_id = body.client_id || row!.client_id;
          break;
        case "New enquiry":
          path = "enquiries";
          Object.assign(body, parent);
          break;
        case "Record meeting":
        case "Schedule follow-up":
        case "Log communication":
          path = {
            "Record meeting": "meetings",
            "Schedule follow-up": "followups",
            "Log communication": "communications",
          }[action];
          Object.assign(body, parent);
          break;
        case "Attach file":
          path =
            "files?" +
            new URLSearchParams(
              Object.entries(parent).map(([k, v]) => [k, String(v)]),
            );
          if (!file) throw Error("Choose a file");
          break;
      }
      const result = await request<Row>(
        path,
        user,
        method,
        action === "Attach file" ? file : body,
        idKey.current,
        text(row, "revision"),
      );
      onSaved(result);
    } catch (e) {
      setError((e as Error).message);
      if (e instanceof CrmError && e.matches.length && action === "New lead")
        setMatches(e.matches);
    } finally {
      setBusy(false);
    }
  }
  const all = fields[action];
  return (
    <Dialog.Root
      open
      onOpenChange={(v) => {
        if (!v && !busy) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="overlay" />
        <Dialog.Content
          className="dialog crm-editor" onEscapeKeyDown={(e) => busy && e.preventDefault()}
          aria-describedby={undefined}
        >
          <div className="dialog-head">
            <Dialog.Title>{action}</Dialog.Title>
            <Dialog.Close className="icon-btn" aria-label="Close editor">
              <X size={18} />
            </Dialog.Close>
          </div>
          {action === "New lead" && (
            <p className="form-intro">
              Only the name is required. Add contact details now or later.
            </p>
          )}
          <form onSubmit={save}>
            <div className="form-grid">
              {(action === "New lead" ? all.slice(0, 6) : all).map(input)}
              {((action === "New enquiry" && !row) ||
                (action === "Edit enquiry" &&
                  !row?.client_id &&
                  !row?.lead_id)) &&
                input(["client_id", "Existing client", "client"])}
            </div>
            {action === "New lead" && (
              <details className="more">
                <summary>Contact details &amp; dates</summary>
                <div className="form-grid">{all.slice(6).map(input)}</div>
              </details>
            )}
            {action === "Archive lead" && (
              <p className="confirm-text">
                Archive <b>{text(row, "name")}</b>? It leaves the pipeline,
                metrics and search, and its open follow-ups are closed. The
                record and its history are kept and stay available under the
                archived filter.
              </p>
            )}
            {action === "Convert lead" && (
              <p className="confirm-text">
                Marks <b>{text(row, "name")}</b> as Won and links it to a
                client. Choose an existing client to avoid duplicating details,
                or leave the selection empty to create one from this lead.
              </p>
            )}
            {action === "New lead" && hints.length > 0 && (
              <div className="match soft">
                <strong>Existing clients with similar details</strong>
                {hints.map((r) => (
                  <a
                    href={recordLink("client", r.id)}
                    target="_blank"
                    rel="noreferrer"
                    key={r.id}
                  >
                    {text(r, "name")}
                  </a>
                ))}
                <small>
                  You can still create a separate opportunity and link it to the
                  client from the lead profile.
                </small>
              </div>
            )}
            {action === "New lead" && matches.length > 0 && (
              <div className="match" role="alert">
                <strong>Possible duplicate leads</strong>
                <small>
                  Matched on normalized email, phone, company name or website
                  domain. Open a match to check it, or record why this is a
                  separate opportunity. The override is kept in the audit
                  history.
                </small>
                {matches.map((r) => (
                  <a
                    href={recordLink("lead", r.id)}
                    target="_blank"
                    rel="noreferrer"
                    key={r.id}
                  >
                    {text(r, "ref")} · {text(r, "name")}
                  </a>
                ))}
                <label>
                  Reason for a separate opportunity
                  <input
                    required
                    minLength={5}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
              </div>
            )}
            {action === "Edit enquiry" &&
              Array.isArray(row?.files) &&
              row.files.map((f: Row) => (
                <a key={f.id} href={"/api/erp/v1/crm/files/" + f.id}>
                  {text(f, "name")}
                </a>
              ))}
            {error && (
              <p role="alert" className="form-error">
                {error}
              </p>
            )}
            <div className="form-actions">
              <button
                type="button"
                className="btn ghost"
                disabled={busy}
                onClick={onClose}
              >
                Cancel
              </button>
            <Button disabled={busy} className={action === "Archive lead" ? "danger-fill" : ""}>
              {busy
                ? "Saving…"
                : action === "Archive lead"
                  ? "Confirm archive"
                  : action === "Convert lead"
                    ? "Confirm conversion"
                    : "Save"}
            </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
