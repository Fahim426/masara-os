"""Central Documents hub: one searchable, read-only index of every stored file and document.

Sources (each keeps its own authorization; this module only lists and links):

* ``billing``  quotations, invoices, receipts and credit notes (PDF rendered on demand)
* ``crm``      files attached to leads, clients and enquiries
* ``project``  files attached to projects and tasks
* ``finance``  receipts and evidence attached to expense requests and finance events

File contents are never read here, only names, sizes and parents. Finance sources need finance
read access, and another founder's draft expense request stays hidden.
"""

from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from migrations.runtime_v7 import (
    clients,
    documents,
    expense_requests,
    finance_files,
    leads,
    projects,
)
from migrations.runtime_v5 import events as crm_events, files as crm_files, project_files
from .config import PREFIX, engine
from .crm import fail
from .schema import users
from .security import identity, record

router = APIRouter(prefix=PREFIX + "/documents-hub")
SOURCES = ("billing", "crm", "project", "finance")
KINDS = {"quotation": "Quotation", "invoice": "Invoice", "receipt": "Receipt", "credit_note": "Credit note"}
BILLING_PAGE = {"quotation": "/admin/quotations", "invoice": "/admin/invoices", "receipt": "/admin/invoices?view=payments", "credit_note": "/admin/invoices?view=credit_notes"}


def reader(request: Request):
    with Session(engine.execution_options(isolation_level="REPEATABLE READ")) as db:
        u = identity(db, request)
        if not u["founder"]:
            record(db, "documents.access.denied", u["id"])
            db.commit()
            fail(403, "Founder access required")
        yield db, u
        db.commit()


def day_of(v):
    if isinstance(v, datetime):
        return v.replace(tzinfo=timezone.utc).astimezone().date() if v.tzinfo else v.date()
    return v


def item(source, key, name, kind, parent, href, date_, size=None, by=None, open_=None):
    return dict(
        source=source, key=f"{source}-{key}", name=name, kind=kind, parent=parent, download=href,
        open=open_, date=day_of(date_).isoformat() if date_ else None, size=size, by=by,
    )


def billing_items(db, needle, start, end):
    day = func.coalesce(documents.c.issue_date, func.date(documents.c.created_at))
    stmt = (
        select(documents.c.id, documents.c.kind, documents.c.number, documents.c.title, documents.c.status, documents.c.client_id,
               documents.c.bill_to, documents.c.revision, day.label("day"))
        .where((documents.c.status != "void") | documents.c.number.is_not(None))
        .order_by(documents.c.id.desc())
    )
    names = dict(db.execute(select(clients.c.id, clients.c.name)).all())
    out = []
    for d in db.execute(stmt).mappings():
        who = names.get(d["client_id"]) or (d["bill_to"] or {}).get("name") or ""
        name = (d["number"] or "Draft") + (f" · {d['title']}" if d["title"] else "")
        if needle and needle not in f"{name} {who} {KINDS[d['kind']]}".lower():
            continue
        if (start and (not d["day"] or d["day"] < start)) or (end and (not d["day"] or d["day"] > end)):
            continue
        out.append(item(
            "billing", d["id"], name, f"{KINDS[d['kind']]} · {d['status']}", {"label": who or "No client", "href": BILLING_PAGE[d["kind"]]},
            f"{PREFIX}/billing/documents/{d['id']}/pdf", d["day"], open_=f"{BILLING_PAGE[d['kind']]}{'&' if '?' in BILLING_PAGE[d['kind']] else '?'}doc={d['id']}",
        ))
    return out


def crm_items(db, needle, start, end):
    """CRM attachments store no timestamp; the date is that of their audited ``file.attached`` event."""
    stmt = (
        select(crm_files.c.id, crm_files.c.name, crm_files.c.lead_id, crm_files.c.client_id, crm_files.c.enquiry_id,
               func.length(crm_files.c.content).label("size"))
        .order_by(crm_files.c.id.desc())
    )
    attached = {}
    for e in db.execute(
        select(crm_events.c.lead_id, crm_events.c.client_id, crm_events.c.enquiry_id, crm_events.c.summary, func.max(crm_events.c.at).label("at"))
        .where(crm_events.c.kind == "file.attached")
        .group_by(crm_events.c.lead_id, crm_events.c.client_id, crm_events.c.enquiry_id, crm_events.c.summary)
    ).mappings():
        attached[(e["lead_id"], e["client_id"], e["enquiry_id"], e["summary"])] = e["at"]
    lead_names = dict(db.execute(select(leads.c.id, leads.c.name)).all())
    client_names = dict(db.execute(select(clients.c.id, clients.c.name)).all())
    out = []
    for f in db.execute(stmt).mappings():
        if f["client_id"]:
            parent = {"label": client_names.get(f["client_id"], "Client"), "href": f"/admin/crm?client={f['client_id']}"}
        elif f["lead_id"]:
            parent = {"label": lead_names.get(f["lead_id"], "Lead"), "href": f"/admin/crm?lead={f['lead_id']}"}
        else:
            parent = {"label": "Enquiry", "href": "/admin/crm?view=enquiries"}
        if needle and needle not in f"{f['name']} {parent['label']}".lower():
            continue
        at = attached.get((f["lead_id"], f["client_id"], f["enquiry_id"], f["name"]))
        d = day_of(at) if at else None
        if (start or end) and (d is None or (start and d < start) or (end and d > end)):
            continue
        out.append(item("crm", f["id"], f["name"], "CRM attachment", parent, f"{PREFIX}/crm/files/{f['id']}", at, f["size"]))
    return out


def project_items(db, needle, start, end):
    stmt = (
        select(project_files.c.id, project_files.c.name, project_files.c.project_id, project_files.c.at, users.c.name.label("by"),
               func.length(project_files.c.content).label("size"))
        .join(users, users.c.id == project_files.c.uploaded_by)
        .order_by(project_files.c.id.desc())
    )
    names = dict(db.execute(select(projects.c.id, projects.c.name)).all())
    out = []
    for f in db.execute(stmt).mappings():
        label = names.get(f["project_id"], "Project")
        if needle and needle not in f"{f['name']} {label} {f['by']}".lower():
            continue
        d = day_of(f["at"])
        if (start and d < start) or (end and d > end):
            continue
        out.append(item("project", f["id"], f["name"], "Project file", {"label": label, "href": f"/admin/projects?project={f['project_id']}&tab=files"},
                        f"{PREFIX}/projects/files/{f['id']}", f["at"], f["size"], f["by"]))
    return out


def finance_items(db, u, needle, start, end):
    stmt = (
        select(finance_files.c.id, finance_files.c.name, finance_files.c.request_id, finance_files.c.event_id, finance_files.c.at,
               expense_requests.c.status.label("req_status"), expense_requests.c.claimant_id, expense_requests.c.id.label("req"),
               users.c.name.label("by"), func.length(finance_files.c.content).label("size"))
        .join(users, users.c.id == finance_files.c.uploaded_by)
        .join(expense_requests, expense_requests.c.id == finance_files.c.request_id, isouter=True)
        .order_by(finance_files.c.id.desc())
    )
    out = []
    for f in db.execute(stmt).mappings():
        if f["request_id"] and f["req_status"] == "draft" and f["claimant_id"] != u["id"]:
            continue
        parent = (
            {"label": f"Expense request #{f['request_id']}", "href": "/admin/accounts?view=requests"}
            if f["request_id"]
            else {"label": f"Finance event #{f['event_id']}", "href": "/admin/accounts?view=transactions"}
        )
        if needle and needle not in f"{f['name']} {parent['label']} {f['by']}".lower():
            continue
        d = day_of(f["at"])
        if (start and d < start) or (end and d > end):
            continue
        out.append(item("finance", f["id"], f["name"], "Finance evidence", parent, f"{PREFIX}/finance/files/{f['id']}", f["at"], f["size"], f["by"]))
    return out


@router.get("")
def hub(
    source: str | None = Query(None, pattern="^(billing|crm|project|finance)$"),
    q_: str | None = Query(None, alias="q", max_length=120),
    start: date | None = None,
    end: date | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(25, ge=1, le=100),
    ctx=Depends(reader),
):
    db, u = ctx
    needle = (q_ or "").strip().lower()
    wanted = [source] if source else list(SOURCES)
    if not u["canReadFinance"]:
        wanted = [s for s in wanted if s not in ("billing", "finance")]
    rows = []
    if "billing" in wanted:
        rows += billing_items(db, needle, start, end)
    if "crm" in wanted:
        rows += crm_items(db, needle, start, end)
    if "project" in wanted:
        rows += project_items(db, needle, start, end)
    if "finance" in wanted:
        rows += finance_items(db, u, needle, start, end)
    rows.sort(key=lambda r: (r["date"] or "", r["key"]), reverse=True)
    counts = {s: sum(1 for r in rows if r["source"] == s) for s in SOURCES}
    return {"items": rows[(page - 1) * size : page * size], "total": len(rows), "page": page, "size": size, "counts": counts}
