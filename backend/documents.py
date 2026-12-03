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


def like(needle, *cols):
    pattern = f"%{needle}%"
    return or_(*[func.lower(func.coalesce(c, "")).like(pattern) for c in cols])


def window(db, stmt, day, ident, start, end, limit):
    """Rows of one source, filtered, newest first and cut to ``limit`` in SQL, plus the total count."""
    if start:
        stmt = stmt.where(day >= start)
    if end:
        stmt = stmt.where(day <= end)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return list(db.execute(stmt.order_by(day.desc(), ident.desc()).limit(limit)).mappings()), total


def billing_items(db, needle, start, end, limit):
    day = func.coalesce(documents.c.issue_date, func.date(documents.c.created_at))
    who = func.coalesce(clients.c.name, func.json_unquote(func.json_extract(documents.c.bill_to, "$.name")), "")
    stmt = (
        select(documents.c.id, documents.c.kind, documents.c.number, documents.c.title, documents.c.status,
               who.label("who"), day.label("day"))
        .outerjoin(clients, clients.c.id == documents.c.client_id)
        .where((documents.c.status != "void") | documents.c.number.is_not(None))
    )
    if needle:
        kinds = [k for k, label in KINDS.items() if needle in label.lower()]
        conds = [like(needle, documents.c.number, documents.c.title, who), documents.c.kind.in_(kinds)]
        if needle in "draft":
            conds.append(documents.c.number.is_(None))
        stmt = stmt.where(or_(*conds))
    found, total = window(db, stmt, day, documents.c.id, start, end, limit)
    out = []
    for d in found:
        name = (d["number"] or "Draft") + (f" · {d['title']}" if d["title"] else "")
        out.append(item(
            "billing", d["id"], name, f"{KINDS[d['kind']]} · {d['status']}", {"label": d["who"] or "No client", "href": BILLING_PAGE[d["kind"]]},
            f"{PREFIX}/billing/documents/{d['id']}/pdf", d["day"], open_=f"{BILLING_PAGE[d['kind']]}{'&' if '?' in BILLING_PAGE[d['kind']] else '?'}doc={d['id']}",
        ))
    return out, total


def crm_items(db, needle, start, end, limit):
    """CRM attachments store no timestamp; the date is that of their audited ``file.attached`` event."""
    at = (
        select(func.max(crm_events.c.at))
        .where(crm_events.c.kind == "file.attached", crm_events.c.summary == crm_files.c.name,
               crm_events.c.lead_id.is_not_distinct_from(crm_files.c.lead_id),
               crm_events.c.client_id.is_not_distinct_from(crm_files.c.client_id),
               crm_events.c.enquiry_id.is_not_distinct_from(crm_files.c.enquiry_id))
        .correlate(crm_files).scalar_subquery()
    )
    day = func.date(at)
    stmt = (
        select(crm_files.c.id, crm_files.c.name, crm_files.c.lead_id, crm_files.c.client_id, crm_files.c.enquiry_id,
               func.length(crm_files.c.content).label("size"), at.label("at"), day.label("day"),
               clients.c.name.label("client"), leads.c.name.label("lead"))
        .outerjoin(clients, clients.c.id == crm_files.c.client_id)
        .outerjoin(leads, leads.c.id == crm_files.c.lead_id)
    )
    if needle:
        conds = [like(needle, crm_files.c.name, clients.c.name, leads.c.name)]
        if needle in "enquiry":
            conds.append(crm_files.c.client_id.is_(None) & crm_files.c.lead_id.is_(None))
        stmt = stmt.where(or_(*conds))
    found, total = window(db, stmt, day, crm_files.c.id, start, end, limit)
    out = []
    for f in found:
        if f["client_id"]:
            parent = {"label": f["client"] or "Client", "href": f"/admin/crm?client={f['client_id']}"}
        elif f["lead_id"]:
            parent = {"label": f["lead"] or "Lead", "href": f"/admin/crm?lead={f['lead_id']}"}
        else:
            parent = {"label": "Enquiry", "href": "/admin/crm?view=enquiries"}
        out.append(item("crm", f["id"], f["name"], "CRM attachment", parent, f"{PREFIX}/crm/files/{f['id']}", f["at"], f["size"]))
    return out, total


def project_items(db, needle, start, end, limit):
    day = func.date(project_files.c.at)
    stmt = (
        select(project_files.c.id, project_files.c.name, project_files.c.project_id, project_files.c.at, users.c.name.label("by"),
               projects.c.name.label("project"), func.length(project_files.c.content).label("size"))
        .join(users, users.c.id == project_files.c.uploaded_by)
        .outerjoin(projects, projects.c.id == project_files.c.project_id)
    )
    if needle:
        stmt = stmt.where(like(needle, project_files.c.name, projects.c.name, users.c.name))
    found, total = window(db, stmt, day, project_files.c.id, start, end, limit)
    return [item("project", f["id"], f["name"], "Project file", {"label": f["project"] or "Project", "href": f"/admin/projects?project={f['project_id']}&tab=files"},
                 f"{PREFIX}/projects/files/{f['id']}", f["at"], f["size"], f["by"]) for f in found], total


def finance_items(db, u, needle, start, end, limit):
    day = func.date(finance_files.c.at)
    label = func.if_(finance_files.c.request_id.is_not(None), func.concat("Expense request #", finance_files.c.request_id),
                     func.concat("Finance event #", finance_files.c.event_id))
    stmt = (
        select(finance_files.c.id, finance_files.c.name, finance_files.c.request_id, finance_files.c.event_id, finance_files.c.at,
               users.c.name.label("by"), func.length(finance_files.c.content).label("size"), label.label("parent"))
        .join(users, users.c.id == finance_files.c.uploaded_by)
        .join(expense_requests, expense_requests.c.id == finance_files.c.request_id, isouter=True)
        # Another founder's draft expense request stays hidden.
        .where(or_(finance_files.c.request_id.is_(None), expense_requests.c.status != "draft", expense_requests.c.claimant_id == u["id"]))
    )
    if needle:
        stmt = stmt.where(like(needle, finance_files.c.name, label, users.c.name))
    found, total = window(db, stmt, day, finance_files.c.id, start, end, limit)
    out = []
    for f in found:
        href = "/admin/accounts?view=requests" if f["request_id"] else "/admin/accounts?view=transactions"
        out.append(item("finance", f["id"], f["name"], "Finance evidence", {"label": f["parent"], "href": href},
                        f"{PREFIX}/finance/files/{f['id']}", f["at"], f["size"], f["by"]))
    return out, total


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
    """Each source is filtered, ordered and cut to the requested page depth in SQL; only that many
    rows per source are merged, so the hub never loads every stored file."""
    db, u = ctx
    needle = (q_ or "").strip().lower()
    wanted = [source] if source else list(SOURCES)
    if not u["canReadFinance"]:
        wanted = [s for s in wanted if s not in ("billing", "finance")]
    limit = page * size
    rows, counts = [], {s: 0 for s in SOURCES}
    for name, fn in (("billing", lambda: billing_items(db, needle, start, end, limit)), ("crm", lambda: crm_items(db, needle, start, end, limit)),
                     ("project", lambda: project_items(db, needle, start, end, limit)), ("finance", lambda: finance_items(db, u, needle, start, end, limit))):
        if name in wanted:
            found, counts[name] = fn()
            rows += found
    # Same order as each source's SQL cut: newest day first, then newest record.
    rows.sort(key=lambda r: (r["date"] or "", r["source"], int(r["key"].rsplit("-", 1)[1])), reverse=True)
    return {"items": rows[(page - 1) * size : page * size], "total": sum(counts.values()), "page": page, "size": size, "counts": counts}
