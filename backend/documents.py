"""Central Documents hub: one searchable, read-only index of every stored file and document.

Sources (each keeps its own authorization; this module only lists and links):

* ``billing``  quotations, invoices, receipts and credit notes (PDF rendered on demand)
* ``crm``      files attached to leads, clients and enquiries
* ``project``  files attached to projects and tasks
* ``finance``  receipts and evidence attached to expense requests and finance events

File contents are never read here, only names, sizes and parents. Finance sources need finance
read access, and another founder's draft expense request stays hidden.
"""

from datetime import date
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, literal, or_, select, union_all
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


def item(source, key, name, kind, parent, href, date_, size=None, by=None, open_=None):
    return dict(
        source=source, key=f"{source}-{key}", name=name, kind=kind, parent=parent, download=href,
        open=open_, date=date_.isoformat() if date_ else None, size=size, by=by,
    )


def like(needle, *cols):
    pattern = f"%{needle}%"
    return or_(*[func.lower(func.coalesce(c, "")).like(pattern) for c in cols])


def dubai_day(utc_column):
    return func.date(func.convert_tz(utc_column, "+00:00", "+04:00"))


def billing_query(needle):
    day = func.coalesce(documents.c.issue_date, dubai_day(documents.c.created_at))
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
    return stmt.subquery()


def billing_items(found):
    out = []
    for d in found:
        name = (d["number"] or "Draft") + (f" · {d['title']}" if d["title"] else "")
        out.append(item(
            "billing", d["id"], name, f"{KINDS[d['kind']]} · {d['status']}", {"label": d["who"] or "No client", "href": BILLING_PAGE[d["kind"]]},
            f"{PREFIX}/billing/documents/{d['id']}/pdf", d["day"], open_=f"{BILLING_PAGE[d['kind']]}{'&' if '?' in BILLING_PAGE[d['kind']] else '?'}doc={d['id']}",
        ))
    return out


def crm_query(needle):
    """CRM attachments store no timestamp; the date is that of their audited ``file.attached`` event."""
    at = (
        select(func.max(crm_events.c.at))
        .where(crm_events.c.kind == "file.attached", crm_events.c.summary == crm_files.c.name,
               crm_events.c.lead_id.is_not_distinct_from(crm_files.c.lead_id),
               crm_events.c.client_id.is_not_distinct_from(crm_files.c.client_id),
               crm_events.c.enquiry_id.is_not_distinct_from(crm_files.c.enquiry_id))
        .correlate(crm_files).scalar_subquery()
    )
    day = dubai_day(at)
    stmt = (
        select(crm_files.c.id, crm_files.c.name, crm_files.c.lead_id, crm_files.c.client_id, crm_files.c.enquiry_id,
               func.length(crm_files.c.content).label("size"), day.label("day"),
               clients.c.name.label("client"), leads.c.name.label("lead"))
        .outerjoin(clients, clients.c.id == crm_files.c.client_id)
        .outerjoin(leads, leads.c.id == crm_files.c.lead_id)
    )
    if needle:
        conds = [like(needle, crm_files.c.name, clients.c.name, leads.c.name)]
        if needle in "enquiry":
            conds.append(crm_files.c.client_id.is_(None) & crm_files.c.lead_id.is_(None))
        stmt = stmt.where(or_(*conds))
    return stmt.subquery()


def crm_items(found):
    out = []
    for f in found:
        if f["client_id"]:
            parent = {"label": f["client"] or "Client", "href": f"/admin/crm?client={f['client_id']}"}
        elif f["lead_id"]:
            parent = {"label": f["lead"] or "Lead", "href": f"/admin/crm?lead={f['lead_id']}"}
        else:
            parent = {"label": "Enquiry", "href": "/admin/crm?view=enquiries"}
        out.append(item("crm", f["id"], f["name"], "CRM attachment", parent, f"{PREFIX}/crm/files/{f['id']}", f["day"], f["size"]))
    return out


def project_query(needle):
    day = dubai_day(project_files.c.at)
    stmt = (
        select(project_files.c.id, project_files.c.name, project_files.c.project_id, day.label("day"), users.c.name.label("by"),
               projects.c.name.label("project"), func.length(project_files.c.content).label("size"))
        .join(users, users.c.id == project_files.c.uploaded_by)
        .outerjoin(projects, projects.c.id == project_files.c.project_id)
    )
    if needle:
        stmt = stmt.where(like(needle, project_files.c.name, projects.c.name, users.c.name))
    return stmt.subquery()


def project_items(found):
    return [item("project", f["id"], f["name"], "Project file", {"label": f["project"] or "Project", "href": f"/admin/projects?project={f['project_id']}&tab=files"},
                 f"{PREFIX}/projects/files/{f['id']}", f["day"], f["size"], f["by"]) for f in found]


def finance_query(u, needle):
    day = dubai_day(finance_files.c.at)
    label = func.if_(finance_files.c.request_id.is_not(None), func.concat("Expense request #", finance_files.c.request_id),
                     func.concat("Finance event #", finance_files.c.event_id))
    stmt = (
        select(finance_files.c.id, finance_files.c.name, finance_files.c.request_id, finance_files.c.event_id, day.label("day"),
               users.c.name.label("by"), func.length(finance_files.c.content).label("size"), label.label("parent"))
        .join(users, users.c.id == finance_files.c.uploaded_by)
        .join(expense_requests, expense_requests.c.id == finance_files.c.request_id, isouter=True)
        # Another founder's draft expense request stays hidden.
        .where(or_(finance_files.c.request_id.is_(None), expense_requests.c.status != "draft", expense_requests.c.claimant_id == u["id"]))
    )
    if needle:
        stmt = stmt.where(like(needle, finance_files.c.name, label, users.c.name))
    return stmt.subquery()


def finance_items(found):
    out = []
    for f in found:
        href = "/admin/accounts?view=requests" if f["request_id"] else "/admin/accounts?view=transactions"
        out.append(item("finance", f["id"], f["name"], "Finance evidence", {"label": f["parent"], "href": href},
                        f"{PREFIX}/finance/files/{f['id']}", f["day"], f["size"], f["by"]))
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
    """Page the authorized union of keys in SQL and hydrate only the selected rows."""
    db, u = ctx
    needle = (q_ or "").strip().lower()
    sources = {
        "billing": (billing_query(needle), billing_items),
        "crm": (crm_query(needle), crm_items),
        "project": (project_query(needle), project_items),
        "finance": (finance_query(u, needle), finance_items),
    }
    keys = []
    for name, (query, _) in sources.items():
        if (source and source != name) or (name in ("billing", "finance") and not u["canReadFinance"]):
            continue
        stmt = select(literal(name).label("source"), query.c.id, query.c.day)
        if start:
            stmt = stmt.where(query.c.day >= start)
        if end:
            stmt = stmt.where(query.c.day <= end)
        keys.append(stmt)
    counts = dict.fromkeys(SOURCES, 0)
    items = {}
    order = []
    if keys:
        index = union_all(*keys).subquery()
        counts.update(db.execute(select(index.c.source, func.count()).group_by(index.c.source)).all())
        if (page - 1) * size < sum(counts.values()):
            order = db.execute(select(index.c.source, index.c.id)
                               .order_by(index.c.day.desc(), index.c.source.desc(), index.c.id.desc())
                               .offset((page - 1) * size).limit(size)).all()
        for name, (query, format_rows) in sources.items():
            ids = [key.id for key in order if key.source == name]
            if ids:
                rows = db.execute(select(query).where(query.c.id.in_(ids))).mappings()
                items.update((row["key"], row) for row in format_rows(rows))
    return {"items": [items[f"{name}-{ident}"] for name, ident in order],
            "total": sum(counts.values()), "page": page, "size": size, "counts": counts}
