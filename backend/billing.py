"""Phase 5 billing API: quotations, invoices, payments, receipts and credit notes.

Documents live in ``documents``. Drafts are editable by their author (quotations) or the
finance founder. Issuing, accepting, voiding, recording payments and credit notes are finance
founder actions, re-checked inside the finance-locked write transaction. Every accounting effect
goes through the Phase 4 gateway ``ledger.post`` and ``ledger.settle``:

* Advance invoice:   Dr Trade receivables / Cr Customer advances (a liability, not revenue)
* Milestone / final: Dr Receivables (amount due) + Dr Customer advances (applied) / Cr Services revenue
                     (a final invoice recognises only what earlier milestone invoices have not)
* Customer payment:  Dr Cash or bank / Cr Receivables (allocated) + Cr Customer advances (any excess)
* Credit note:       Dr Services revenue (or Customer advances) / Cr Receivables, settled to the invoice
* Refund of credit:  Dr Receivables / Cr Cash or bank, settled to the credit note

Quotations carry no accounting. Issued documents are immutable (database triggers); the snapshot
frozen at issue is the single source for previews and PDFs.
"""

import hashlib
import uuid
import json
import os
import re
from datetime import date, timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from migrations.runtime_v7 import (
    clients,
    company_profile,
    counterparties,
    document_events,
    document_lines,
    documents,
    enquiries,
    events,
    followups,
    leads,
    number_series,
    payment_allocations,
    payments,
    projects,
)
from .config import DOCUMENTS, LOCAL, PREFIX, PRODUCTION, engine
from .crm import event as crm_event, fail, insert, now, out, today, touch
from .schema import users
from .security import COOKIE, identity, record
from . import billing_models as bm
from . import docrender
from . import ledger as L
from .finance import reader, write, audit
from .ledger import ZERO, Line, check_project_party, q, s
from .numwords import dirhams_in_words

router = APIRouter(prefix=PREFIX + "/billing")
PREFIX_COL = {"quotation": "quote_prefix", "invoice": "invoice_prefix", "receipt": "receipt_prefix", "credit_note": "credit_prefix"}
SERIES = {"quotation": "QUO", "invoice": "INV", "receipt": "RCT", "credit_note": "CRN"}
PDF_DIR = DOCUMENTS  # per environment: .local/documents/<env>/<id>.pdf
HTML_HEADERS = {
    # Strict document policy: no scripts, no network, embeddable only by ERP pages (sandboxed iframe).
    "Content-Security-Policy": "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
}


# ---------- access and small helpers ----------


def founder_post(request: Request):
    """Authenticated founder with CSRF check and no finance lock (previews only)."""
    with Session(engine.execution_options(isolation_level="REPEATABLE READ")) as db:
        u = identity(db, request, True)
        if not u["founder"]:
            record(db, "finance.write.denied", u["id"])
            db.commit()
            fail(403, "Founder access required")
        yield db, u
        db.commit()


def fmt(d) -> str:
    return d.strftime("%d %b %Y") if d else ""


def profile(db) -> dict:
    return dict(db.execute(select(company_profile).where(company_profile.c.id == 1)).mappings().one())


def devent(db, u, doc_id, kind, summary):
    insert(db, document_events, document_id=doc_id, actor=u["id"], kind=kind, summary=summary[:500], at=now())


def doc_row(db, i, kind=None, lock=False):
    stmt = select(documents).where(documents.c.id == i)
    if lock:
        stmt = stmt.with_for_update()
    row = db.execute(stmt).mappings().first()
    if row is None or (kind and row["kind"] != kind):
        fail(404, "Record not found")
    return dict(row)


def doc_lines(db, i):
    return [dict(r) for r in db.execute(select(document_lines).where(document_lines.c.document_id == i).order_by(document_lines.c.position)).mappings()]


def new_lines(lines):
    return [{k: v for k, v in l.items() if k not in ("id", "document_id")} for l in lines]


# ---------- line arithmetic ----------


def calc_lines(inputs):
    result = []
    for n, ln in enumerate(inputs, 1):
        gross = q(ln.quantity * ln.rate)
        kind, value = ln.discount_kind, q(ln.discount_value)
        if kind == "percent":
            if value > 100:
                fail(422, f"Line {n}: a percentage discount cannot exceed 100")
            disc = q(gross * value / 100)
        elif kind == "fixed":
            if value > gross:
                fail(422, f"Line {n}: the discount cannot exceed the line amount")
            disc = value
        elif kind == "complimentary":
            disc, value = gross, ZERO
        else:
            disc, value = ZERO, ZERO
        result.append(
            dict(position=n, title=ln.title, description=ln.description, quantity=ln.quantity, rate=q(ln.rate),
                 discount_kind=kind, discount_value=value, gross=gross, net=gross - disc)
        )
    return result


def totals_of(lines):
    gross = sum((l["gross"] for l in lines), ZERO)
    net = sum((l["net"] for l in lines), ZERO)
    return gross, gross - net, net


def discount_label(l) -> str:
    k = l["discount_kind"]
    if k == "percent":
        return f"{Decimal(l['discount_value']).normalize():f} %"
    if k == "fixed":
        return "– " + docrender.money(l["discount_value"])
    if k == "complimentary":
        return "100 %"
    return "0 %"


def qty_text(v) -> str:
    v = Decimal(v)
    return f"{v:.0f}" if v == v.to_integral() else f"{v.normalize():f}"


# ---------- parties and links ----------


def party_names(db):
    return dict(db.execute(select(clients.c.id, clients.c.name)).all())


def bill_to_for(db, client_id, lead_id):
    if client_id:
        c = db.execute(select(clients).where(clients.c.id == client_id)).mappings().first()
        if c is None:
            fail(422, "Unknown client")
        address = c["billing"] or c["address"]
        return dict(name=c["name"], lines=[x for x in (address, c["country"], c["email"]) if x])
    if lead_id:
        ld = db.execute(select(leads).where(leads.c.id == lead_id)).mappings().first()
        if ld is None:
            fail(422, "Unknown lead")
        place = ", ".join(x for x in (ld["location"], ld["country"]) if x)
        attn = ("Attn: " + ld["contact"]) if ld["contact"] else ""
        return dict(name=ld["name"], lines=[x for x in (place, attn, ld["email"]) if x])
    fail(422, "Choose a client or a lead")


def check_links(db, b):
    for table, value, label in ((enquiries, b.enquiry_id, "enquiry"), (projects, b.project_id, "project"), (leads, b.lead_id, "lead"), (clients, b.client_id, "client")):
        if value and not db.scalar(select(table.c.id).where(table.c.id == value)):
            fail(422, f"Unknown {label}")
    check_project_party(db, b.project_id, b.client_id, b.lead_id)


def next_doc_number(db, kind, d: date):
    series = f"{SERIES[kind]}-{d.year}"
    n = db.scalar(select(number_series.c.next).where(number_series.c.series == series).with_for_update())
    if n is None:
        db.execute(number_series.insert().values(series=series, next=2))
        n = 1
    else:
        db.execute(number_series.update().where(number_series.c.series == series).values(next=n + 1))
    return f"{profile(db)[PREFIX_COL[kind]]}-{d.year}-{n:03d}"


# ---------- ledger lookups for invoices ----------


def ar_line(db, event_id):
    if not event_id:
        return None
    for l in L.entry_lines(db, event_id):
        if l["control"] == "receivable" and l["debit"] > 0:
            return l
    return None


def credited_total(db, invoice_id, as_of=None):
    cut = [documents.c.issue_date <= as_of] if as_of else []
    return q(
        db.scalar(
            select(func.coalesce(func.sum(documents.c.total), 0)).where(
                documents.c.parent_id == invoice_id, documents.c.kind == "credit_note", documents.c.status == "issued", *cut
            )
        )
    )


def invoice_state(db, d, as_of=None):
    """Derived collection status. The ledger residual on the invoice's receivable line is the truth.

    With ``as_of`` the balance is the residual at that date (allocations, credits and a void's
    reversal dated later are excluded), so historical reports do not use present-day figures."""
    today_ = as_of or today()
    if d["status"] == "void" and not (as_of and d["event_id"]):
        return dict(state="void", balance=ZERO, settled=ZERO, overdue_days=0, credited=ZERO)
    if d["status"] == "draft":
        return dict(state="draft", balance=q(d["amount_due"]), settled=ZERO, overdue_days=0, credited=ZERO)
    line = ar_line(db, d["event_id"])
    balance = q(L.residual(db, line["id"], as_of)) if line else ZERO
    due = q(d["amount_due"])
    late = (today_ - d["due_date"]).days if d["due_date"] and balance > 0 else 0
    if balance <= 0:
        state = "paid"
    elif late > 0:
        state = "overdue"
    elif balance < due:
        state = "partial"
    else:
        state = "issued"
    return dict(state=state, balance=balance, settled=due - balance, overdue_days=max(late, 0), credited=credited_total(db, d["id"], as_of))


def issued_invoices(db, parent_id):
    return [dict(r) for r in db.execute(select(documents).where(documents.c.parent_id == parent_id, documents.c.kind == "invoice", documents.c.status == "issued")).mappings()]


def net_of_credits(db, inv):
    return q(inv["total"]) - credited_total(db, inv["id"])


def family_advance_events(db, parent_id):
    """Postings of the issued advance invoices of one accepted quotation (that family's advances)."""
    if not parent_id:
        return []
    return list(db.scalars(select(documents.c.event_id).where(
        documents.c.parent_id == parent_id, documents.c.kind == "invoice", documents.c.inv_type == "advance",
        documents.c.event_id.is_not(None))))


def reserved_advance_events(db):
    """Advance invoices raised against a quotation are earned only by that quotation's own invoices."""
    return list(db.scalars(select(documents.c.event_id).where(
        documents.c.kind == "invoice", documents.c.inv_type == "advance", documents.c.parent_id.is_not(None),
        documents.c.event_id.is_not(None))))


def advance_pools(db, parent_id, cp, as_of):
    """(family, deposits): the quotation's own advances first, then the customer's unreserved deposits."""
    if not cp:
        return [], []
    family = L.advance_sources(db, cp, as_of, only_events=family_advance_events(db, parent_id)) if parent_id else []
    deposits = L.advance_sources(db, cp, as_of, exclude_events=reserved_advance_events(db))
    return family, deposits


def family_usage(db, quotation_id):
    """Daily contractual usage = earned revenue + remaining advances raised on this quotation.
    Include credits, voids and compensating settlements on their respective effective dates.
    Applying an unrelated customer deposit never frees scope on the contract."""
    return db.execute(text("""
        WITH invoices AS (
            SELECT id, event_id, inv_type FROM documents
            WHERE parent_id=:qid AND kind='invoice' AND event_id IS NOT NULL
        ), sources AS (
            SELECT event_id FROM invoices UNION ALL
            SELECT c.event_id FROM documents c JOIN invoices i ON i.id=c.parent_id
            WHERE c.kind='credit_note' AND c.status='issued'
        ), family_events AS (
            SELECT event_id FROM sources UNION ALL
            SELECT e.id FROM finance_events e JOIN sources s ON s.event_id=e.reverses
        ), advances AS (
            SELECT l.id, l.credit, j.effective_date
            FROM invoices i JOIN journal_entries j ON j.event_id=i.event_id
            JOIN journal_lines l ON l.entry_id=j.id JOIN accounts a ON a.id=l.account_id
            WHERE i.inv_type='advance' AND a.control='advance' AND l.credit>0
        ), movements AS (
            SELECT j.effective_date day_, l.credit-l.debit amount
            FROM family_events e JOIN journal_entries j ON j.event_id=e.event_id
            JOIN journal_lines l ON l.entry_id=j.id JOIN accounts a ON a.id=l.account_id
            WHERE a.kind='income'
            UNION ALL SELECT effective_date, credit FROM advances
            UNION ALL SELECT s.effective_date, IF(s.reverses IS NULL,-s.amount,s.amount)
            FROM settlements s JOIN advances a ON a.id=s.credit_line
        )
        SELECT day_, SUM(SUM(amount)) OVER (ORDER BY day_) used
        FROM movements GROUP BY day_ ORDER BY day_
    """), {"qid": quotation_id}).all()


def billing_plan(db, quote):
    """What has been billed against an accepted quotation, and what remains."""
    inv = issued_invoices(db, quote["id"])
    adv = sum((net_of_credits(db, i) for i in inv if i["inv_type"] == "advance"), ZERO)
    ms = sum((net_of_credits(db, i) for i in inv if i["inv_type"] == "milestone"), ZERO)
    final = [i for i in inv if i["inv_type"] == "final"]
    unapplied = ZERO
    for ev in family_advance_events(db, quote["id"]):
        line = next((l for l in L.entry_lines(db, ev) if l["control"] == "advance" and l["credit"] > 0), None)
        unapplied += L.residual(db, line["id"]) if line else ZERO
    total = q(quote["total"])
    usage = family_usage(db, quote["id"])
    used = usage[-1].used if usage else ZERO
    return dict(
        quotation_total=s(total), advance_invoiced=s(adv), milestone_invoiced=s(ms),
        advance_unapplied=s(max(unapplied, ZERO)),
        remaining=s(ZERO if final else max(total - used, ZERO)), final_issued=bool(final),
    )


def figures(db, d, total, cp, requested, as_of=None):
    """Prior billing and advance application for an invoice, from the ledger's open advance items.

    A final invoice always applies the whole unapplied advance of its own quotation, so the
    quotation's advance, milestone and final billing together equal the accepted total. Any
    further amount requested comes from the customer's unreserved deposits. A milestone applies
    what is requested, its own quotation's advance first."""
    t = d["inv_type"]
    prior = apply = ZERO
    if t in ("milestone", "final"):
        if t == "final" and d["parent_id"]:
            day = as_of or today()
            voided = select(events.c.reverses).where(events.c.reverses.is_not(None), events.c.effective_date <= day)
            milestones = db.execute(select(documents).where(
                documents.c.parent_id == d["parent_id"], documents.c.inv_type == "milestone",
                documents.c.event_id.is_not(None), documents.c.issue_date <= day, documents.c.event_id.not_in(voided),
            )).mappings()
            prior = sum((q(i["total"]) - credited_total(db, i["id"], day) for i in milestones), ZERO)
        room = max(total - prior, ZERO)
        family, deposits = advance_pools(db, d["parent_id"], cp, as_of or today())
        fam, dep = sum((c for _, c in family), ZERO), sum((c for _, c in deposits), ZERO)
        if t == "final" and d["parent_id"]:
            own = min(fam, room)
        else:
            own = min(fam, room if requested is None else q(requested))
        extra = ZERO if requested is None else max(q(requested) - own, ZERO)
        if extra > dep:
            fail(409, f"Only AED {s(fam + dep)} of this customer's advance is available to apply"
                      + (f" (AED {s(fam)} from this quotation's advance invoices)" if d["parent_id"] else ""))
        apply = own + extra
        if apply > room:
            fail(422, "The advance applied cannot exceed the amount being earned on this invoice")
    due = total - prior - apply
    if due < 0:
        fail(422, "Amounts already billed exceed this invoice's total")
    return prior, apply, due


# ---------- snapshot ----------


def company_block(p):
    keys = ("legal_name", "trade_name", "tagline", "address", "city", "country", "phone", "email", "website", "tax_number")
    block = {k: p[k] for k in keys}
    block["footer"] = p["footer_text"]
    return block


def bank_rows(p):
    rows = [
        ("Account name", p["bank_account_name"]), ("Bank", p["bank_name"]), ("Account no.", p["bank_account_no"]),
        ("IBAN", p["bank_iban"]), ("SWIFT code", p["bank_swift"]), ("Routing no.", p["bank_routing"]),
    ]
    return [[k, v] for k, v in rows if v]


def split_terms(text_):
    return [t.strip() for t in (text_ or "").splitlines() if t.strip()]


def build_snapshot(db, d, lines, *, number=None, draft=False, extra=None):
    """Everything a document shows, frozen at issue. Draft previews use the same function."""
    ex = extra or {}
    p = ex.get("profile") or profile(db)
    kind = d["kind"]
    num = number or d.get("number") or "Draft"
    gross, disc, net = totals_of(lines) if lines else (ZERO, ZERO, ZERO)
    items = [
        dict(
            n=i, title=l["title"], description=l["description"], qty=qty_text(l["quantity"]), rate=s(l["rate"]),
            gross=s(l["gross"]), amount=s(l["net"]), discount_kind=l["discount_kind"], discount_label=discount_label(l),
            complimentary=l["discount_kind"] == "complimentary",
        )
        for i, l in enumerate(lines, 1)
    ]
    blank = {"name": "", "lines": []}
    snap = dict(kind=kind, number=num, draft=draft, company=company_block(p), lines=items, currency="AED",
                bill_to=dict(label="Bill to", **(d.get("bill_to") or blank)),
                subtotal=s(gross), discount_total=s(disc), total=s(net), notes=d.get("notes") or "")
    if kind != "quotation":
        # The accountant-approved policy in force when the document was issued. No tax line is
        # charged by MASARA OS; the policy decides the treatment (see docs/ACCOUNTING_DESIGN.md).
        snap["policy"] = dict(tax_policy_ref=p.get("tax_policy_ref") or "", cutover_date=str(p.get("cutover_date") or ""),
                              tax_number=p.get("tax_number") or "", tax_charged="0.00")
    issue = d.get("issue_date") or today()
    sub_rows = [dict(label="Sub total", value=docrender.money(gross))] + ([dict(label="Discount", value="– " + docrender.money(disc))] if disc else [])
    if kind == "quotation":
        snap.update(
            title="Quotation",
            meta=[["Quote no.", num], ["Date", fmt(issue)], ["Valid until", fmt(d.get("due_date"))], ["Your reference", d.get("reference")], ["Revision", f"R{d['revision']}" if d["revision"] > 1 else ""]],
            totals=sub_rows, grand=dict(label="Total", value="AED " + docrender.money(net)), words=dirhams_in_words(net),
            terms=split_terms(d.get("terms")), bank=bank_rows(p), show_acceptance=True,
        )
    elif kind == "invoice":
        prior, apply, due = q(d["prior_billed"]), q(d["advance_applied"]), q(d["amount_due"])
        label = dict(advance="Advance payment", milestone="Milestone", final="Final").get(d["inv_type"], "")
        totals = list(sub_rows)
        if prior or apply:
            totals.append(dict(label="Invoice total", value=docrender.money(net), strong=True))
            if prior:
                totals.append(dict(label="Less: milestones already billed", value="– " + docrender.money(prior)))
            if apply:
                totals.append(dict(label="Less: advance applied", value="– " + docrender.money(apply)))
        snap.update(
            title="Invoice",
            meta=[["Invoice no.", num], ["Date", fmt(issue)], ["Due date", fmt(d.get("due_date"))], ["Type", label],
                  ["Quotation", ex.get("parent_number", "")], ["Your reference", d.get("reference")], ["Project", ex.get("project", "")]],
            totals=totals, grand=dict(label="Amount due" if (prior or apply) else "Total", value="AED " + docrender.money(due)),
            words=dirhams_in_words(due), terms=split_terms(d.get("terms")), bank=bank_rows(p),
        )
    elif kind == "credit_note":
        snap.update(
            title="Credit note",
            meta=[["Credit note no.", num], ["Date", fmt(issue)], ["Against invoice", ex.get("parent_number", "")]],
            bill_to=dict(label="Credit to", **(d.get("bill_to") or blank)),
            totals=sub_rows, grand=dict(label="Total credit", value="AED " + docrender.money(net)), words=dirhams_in_words(net),
            terms=[], bank=[], notes=("Reason: " + d["closed_reason"]) if d.get("closed_reason") else d.get("notes", ""),
        )
    elif kind == "receipt":
        amount = ex.get("amount", "0")
        snap.update(
            title="Payment receipt", lines=[],
            meta=[["Receipt no.", num], ["Date", fmt(issue)], ["Method", ex.get("method", "").title()], ["Reference", ex.get("reference", "")]],
            bill_to=dict(label="Received from", **(d.get("bill_to") or blank)),
            applied=ex.get("applied", []), applied_label="Applied to", totals=[],
            grand=dict(label="Amount received", value="AED " + docrender.money(amount)),
            words=dirhams_in_words(amount), words_label="Amount in words", terms=[], bank=[], stamp="Received", notes=ex.get("note", ""),
        )
    return snap


def canonical_snapshot(snap):
    return json.dumps(jsonable_encoder(snap), sort_keys=True, ensure_ascii=False)


def snapshot_hash(snap) -> str:
    return hashlib.sha256(canonical_snapshot(snap).encode()).hexdigest()


def issue_digest(db, snap):
    canonical = canonical_snapshot(snap)
    db.execute(text("SET @masara_snapshot=:canonical"), {"canonical": canonical})
    return hashlib.sha256(canonical.encode()).hexdigest()


def draft_extra(db, d):
    ex = {}
    if d.get("parent_id"):
        ex["parent_number"] = doc_row(db, d["parent_id"])["number"] or ""
    if d.get("project_id"):
        ex["project"] = db.scalar(select(projects.c.name).where(projects.c.id == d["project_id"])) or ""
    return ex


def current_snapshot(db, d, lines=None):
    if d["number"] and d["status"] != "draft":
        snap = d["snapshot"]
        snap = json.loads(snap) if isinstance(snap, str) else snap
        if not snap or snapshot_hash(snap) != d["snapshot_hash"]:
            fail(409, "The issued document snapshot failed integrity verification")
        return snap
    lines = lines if lines is not None else doc_lines(db, d["id"])
    return build_snapshot(db, d, lines, draft=True, extra=draft_extra(db, d))


# ---------- reads ----------


def doc_summary(db, d, names=None):
    names = names if names is not None else party_names(db)
    r = out(d)
    r.pop("snapshot", None)
    r["client_name"] = names.get(d["client_id"]) or (d["bill_to"] or {}).get("name") or ""
    r["status_effective"] = d["status"]
    if d["kind"] == "invoice":
        st = invoice_state(db, d)
        r.update(state=st["state"], balance=s(st["balance"]), settled=s(st["settled"]), overdue_days=st["overdue_days"], credited=s(st["credited"]))
        r["status_effective"] = st["state"]
    elif d["kind"] == "quotation" and d["status"] == "issued" and d["due_date"] and d["due_date"] < today():
        r["status_effective"] = "expired"
    return r


@router.get("/profile")
def get_profile(ctx=Depends(reader)):
    db, u = ctx
    p = profile(db)
    p["updated_at"] = p["updated_at"].isoformat() if p["updated_at"] else None
    p["cutover_date"] = p["cutover_date"].isoformat() if p["cutover_date"] else None
    p["warnings"] = [
        m for m, bad in (
            ("Bank details are missing from quotations and invoices", not bank_rows(p)),
            ("Phone and email are missing from the document header", not (p["phone"] or p["email"])),
            ("No accountant-approved tax policy reference is recorded; production invoicing stays blocked", not p["tax_policy_ref"]),
            ("No cutover date is recorded; production invoicing stays blocked", not p["cutover_date"]),
        ) if bad
    ]
    return p


@router.put("/profile")
def put_profile(b: bm.ProfileIn, request: Request):
    def run(db, u):
        if profile(db)["version"] != b.version:
            fail(409, "This record changed. Refresh before saving.")
        db.execute(
            company_profile.update().where(company_profile.c.id == 1).values(
                **b.model_dump(exclude={"version"}, exclude_unset=True), updated_at=now(), updated_by=u["id"], version=company_profile.c.version + 1
            )
        )
        audit(db, u, "profile.updated")
        return {"ok": True, "version": b.version + 1}

    return write(request, b, run, keyed=False, fresh=True)


def visible(stmt):
    """Discarded drafts (voided before a number was ever assigned) are hidden."""
    return stmt.where((documents.c.status != "void") | documents.c.number.is_not(None))


@router.get("/documents")
def list_documents(
    kind: str | None = Query(None, pattern="^(quotation|invoice|receipt|credit_note)$"),
    status: str | None = Query(None, max_length=20),
    client_id: int | None = None,
    project_id: int | None = None,
    q_: str | None = Query(None, alias="q", max_length=120),
    start: date | None = None,
    end: date | None = None,
    latest: bool = True,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    ctx=Depends(reader),
):
    db, u = ctx
    stmt = visible(select(documents)).order_by(documents.c.id.desc())
    if kind:
        stmt = stmt.where(documents.c.kind == kind)
    if client_id:
        stmt = stmt.where(documents.c.client_id == client_id)
    if project_id:
        stmt = stmt.where(documents.c.project_id == project_id)
    day = func.coalesce(documents.c.issue_date, func.date(documents.c.created_at))
    if start:
        stmt = stmt.where(day >= start)
    if end:
        stmt = stmt.where(day <= end)
    names = party_names(db)
    result, seen = [], set()
    needle = (q_ or "").lower()
    for d in (dict(m) for m in db.execute(stmt).mappings()):
        if latest and d["kind"] == "quotation":
            if d["group_id"] in seen:
                continue
            seen.add(d["group_id"])
        row = doc_summary(db, d, names)
        if status and status not in (row["status_effective"], d["status"]):
            continue
        if needle and not any(needle in (x or "").lower() for x in (row["client_name"], d["number"], d["title"], d["reference"])):
            continue
        result.append(row)
    return {"items": result[(page - 1) * size : page * size], "total": len(result), "page": page, "size": size}


def detail(db, d):
    r = doc_summary(db, d)
    r["lines"] = []
    for l in doc_lines(db, d["id"]):
        o = out(l)
        o["discount_label"] = discount_label(l)
        r["lines"].append(o)
    r["events"] = [
        out(e_)
        for e_ in db.execute(
            select(document_events, users.c.name.label("actor_name"))
            .join(users, users.c.id == document_events.c.actor, isouter=True)
            .where(document_events.c.document_id == d["id"])
            .order_by(document_events.c.id.desc())
        ).mappings()
    ]
    names = dict(db.execute(select(users.c.id, users.c.name)).all())
    r["created_by_name"], r["issued_by_name"] = names.get(d["created_by"]), names.get(d["issued_by"])
    if d["parent_id"]:
        parent = doc_row(db, d["parent_id"])
        r["parent"] = dict(id=parent["id"], number=parent["number"], kind=parent["kind"], total=s(parent["total"]))
    children = lambda kind: [doc_summary(db, dict(m)) for m in db.execute(select(documents).where(documents.c.parent_id == d["id"], documents.c.kind == kind).order_by(documents.c.id)).mappings()]
    if d["kind"] == "quotation":
        r["revisions"] = [
            dict(id=x.id, number=x.number, revision=x.revision, status=x.status)
            for x in db.execute(select(documents.c.id, documents.c.number, documents.c.revision, documents.c.status).where(documents.c.group_id == d["group_id"]).order_by(documents.c.revision))
        ]
        r["invoices"] = children("invoice")
        if d["status"] == "accepted":
            r["plan"] = billing_plan(db, d)
    if d["kind"] == "invoice":
        r["credit_notes"] = children("credit_note")
        r["payments"] = [
            out(row) | {"reversed": bool(db.scalar(select(events.c.id).where(events.c.reverses == row["event_id"])))}
            for row in db.execute(
                select(payments.c.id, payments.c.number, payments.c.effective_date, payments.c.method, payments.c.reference, payments.c.event_id, payment_allocations.c.amount.label("applied"))
                .join(payment_allocations, payment_allocations.c.payment_id == payments.c.id)
                .where(payment_allocations.c.document_id == d["id"])
                .order_by(payments.c.id)
            ).mappings()
        ]
    if d["kind"] == "credit_note" and d["event_id"]:
        line = credit_line(db, d)
        r["unapplied"] = s(L.residual(db, line["id"])) if line else "0.00"
    if d["kind"] == "receipt" and d["payment_id"]:
        pm = db.execute(select(payments).where(payments.c.id == d["payment_id"])).mappings().first()
        r["payment"] = out(pm) | {"reversed": bool(db.scalar(select(events.c.id).where(events.c.reverses == pm["event_id"])))}
    return r


@router.get("/documents/{i:int}")
def get_document(i: int, ctx=Depends(reader)):
    db, u = ctx
    return detail(db, doc_row(db, i))


@router.get("/documents/{i:int}/preview.html")
def preview_html(i: int, ctx=Depends(reader)):
    db, u = ctx
    return Response(docrender.render_html(current_snapshot(db, doc_row(db, i))), media_type="text/html", headers=HTML_HEADERS)


def draft_from_input(db, kind, b):
    """Assemble an unsaved draft (document dict and calculated lines) from request input."""
    check_links(db, b)
    lines = calc_lines(b.lines)
    net = totals_of(lines)[2]
    p = profile(db)
    d = dict(
        kind=kind, number=None, revision=1, status="draft", inv_type=b.inv_type, parent_id=b.parent_id, project_id=b.project_id,
        client_id=b.client_id, lead_id=b.lead_id, title=b.title, reference=b.reference, issue_date=today(), due_date=b.due_date,
        notes=b.notes, bill_to=bill_to_for(db, b.client_id, b.lead_id),
        terms="\n".join(b.terms) if b.terms is not None else (p["invoice_terms"] if kind == "invoice" else p["quote_terms"]),
        total=net, prior_billed=ZERO, advance_applied=ZERO, amount_due=net,
    )
    if not d["due_date"]:
        d["due_date"] = today() + timedelta(days=p["quote_valid_days"] if kind == "quotation" else p["payment_terms_days"])
    if kind == "invoice" and b.advance_apply is not None:
        d["advance_applied"] = q(b.advance_apply)
        d["amount_due"] = net - d["advance_applied"]
    return d, lines


@router.post("/preview/{kind}")
def preview_draft(kind: str, b: bm.DocIn, ctx=Depends(founder_post)):
    db, u = ctx
    if kind not in ("quotation", "invoice"):
        fail(404, "Unknown document type")
    d, lines = draft_from_input(db, kind, b)
    snap = build_snapshot(db, d, lines, draft=True, extra=draft_extra(db, d))
    return Response(docrender.render_html(snap), media_type="text/html", headers=HTML_HEADERS)


@router.get("/documents/{i:int}/pdf")
def download_pdf(i: int, request: Request, inline: bool = False, ctx=Depends(reader)):
    db, u = ctx
    d = doc_row(db, i)
    snap = current_snapshot(db, d)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", d["number"] or f"draft-{i}")
    page = docrender.render_html(snap)
    db.commit()  # release the read snapshot before any wait on the renderer
    if d["status"] == "draft":
        pdf = docrender.render_pdf(page)
    else:
        u = dict(u, pdf_session=request.cookies.get(COOKIE, ""))
        pdf = cached_pdf(db, u, d, page)
    record(db, "document.pdf", u["id"], f"document:{i}", d["number"] or "draft")
    return Response(
        pdf, media_type="application/pdf",
        headers={"Content-Disposition": f"{'inline' if inline else 'attachment'}; filename={safe}.pdf", "X-Content-Type-Options": "nosniff"},
    )


def cached_pdf(db, u, d, page):
    """Serve the exact bytes that were verified.

    The first render is recorded (its digest set once, never replaced) and published atomically. A
    cached file that no longer matches is quarantined. A re-render is served only if it reproduces
    the recorded digest; otherwise the original must be restored from backup, because the
    authoritative bytes of an issued document are never silently replaced."""
    i = d["id"]
    path = PDF_DIR / f"{i}.pdf"

    def published():
        # The row lock serializes filesystem decisions across workers. Always re-read
        # the current digest, even when the request already loaded this document.
        expected = db.scalar(select(documents.c.pdf_sha256).where(documents.c.id == i).with_for_update())
        if path.is_file() and expected:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() == expected:
                return expected, data
            quarantine = PDF_DIR / "quarantine"
            quarantine.mkdir(parents=True, exist_ok=True)
            os.replace(path, quarantine / f"{i}-{uuid.uuid4().hex}.pdf")
            record(db, "document.pdf.quarantined", u["id"], f"document:{i}", "cached bytes differed from the recorded digest")
        return expected, None

    _, data = published()
    db.commit()
    if data is not None:
        return data
    pdf = docrender.render_pdf(page)
    digest = hashlib.sha256(pdf).hexdigest()
    expected, data = published()
    if data is not None:
        return data
    if expected and digest != expected:
        record(db, "document.pdf.unavailable", u["id"], f"document:{i}", "original bytes missing; re-render differs")
        db.commit()
        fail(409, f"The original PDF of {d['number']} is unavailable. Restore the original from backup.")
    if not expected:
        db.execute(text("SET @masara_session=:raw"), {"raw": u["pdf_session"]})
        db.execute(documents.update().where(documents.c.id == i).values(pdf_sha256=digest))
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PDF_DIR / f".{i}.{uuid.uuid4().hex}.tmp"
    try:
        tmp.write_bytes(pdf)
        os.replace(tmp, path)
        db.commit()
    finally:
        tmp.unlink(missing_ok=True)
    return pdf


# ---------- drafts ----------


def save_lines(db, doc_id, lines):
    db.execute(document_lines.delete().where(document_lines.c.document_id == doc_id))
    for l in lines:
        insert(db, document_lines, document_id=doc_id, **l)


def check_invoice_links(db, b):
    if not b.client_id:
        fail(422, "Choose the client to invoice")
    if not b.inv_type:
        fail(422, "Choose the invoice type")
    if b.parent_id:
        parent = doc_row(db, b.parent_id, "quotation")
        if parent["status"] != "accepted":
            fail(409, "Invoice only against an accepted quotation")
        if parent["client_id"] != b.client_id:
            fail(422, "The quotation belongs to a different client")


def terms_text(db, kind, b):
    p = profile(db)
    return "\n".join(b.terms) if b.terms is not None else (p["invoice_terms"] if kind == "invoice" else p["quote_terms"])


def create_doc(db, u, kind, b):
    check_links(db, b)
    if kind == "invoice":
        check_invoice_links(db, b)
    bill = bill_to_for(db, b.client_id, b.lead_id if kind == "quotation" else None)
    lines = calc_lines(b.lines)
    gross, disc, net = totals_of(lines)
    i = insert(
        db, documents, kind=kind, status="draft", client_id=b.client_id, lead_id=b.lead_id if kind == "quotation" else None,
        enquiry_id=b.enquiry_id, project_id=b.project_id, parent_id=b.parent_id if kind == "invoice" else None,
        inv_type=b.inv_type if kind == "invoice" else None, title=b.title, reference=b.reference, due_date=b.due_date,
        notes=b.notes, terms=terms_text(db, kind, b), bill_to=bill, subtotal=gross, discount_total=disc, total=net, amount_due=net,
        created_by=u["id"], created_at=now(), updated_at=now(), currency="AED",
    )
    if kind == "quotation":
        db.execute(documents.update().where(documents.c.id == i).values(group_id=i))
    save_lines(db, i, lines)
    if kind == "invoice":
        cp = L.customer_for_client(db, b.client_id)
        prior, apply, due = figures(db, doc_row(db, i), net, cp, b.advance_apply)
        db.execute(documents.update().where(documents.c.id == i).values(counterparty_id=cp, prior_billed=prior, advance_applied=apply, amount_due=due))
    devent(db, u, i, "draft.created", f"Draft {kind.replace('_', ' ')} created")
    audit(db, u, f"{kind}.draft.created")
    return {"id": i}


def edit_doc(db, u, i, kind, b):
    d = doc_row(db, i, kind, lock=True)
    if d["status"] != "draft":
        fail(409, "Issued documents cannot be edited. Revise a quotation or issue a credit note.")
    if b.version is None or d["version"] != b.version:
        fail(409, "This record changed. Refresh before saving.")
    if d["created_by"] != u["id"] and not u["canWriteFinance"]:
        fail(403, "Only the author or the finance founder can edit this draft")
    check_links(db, b)
    if kind == "invoice":
        check_invoice_links(db, b)
    lines = calc_lines(b.lines)
    gross, disc, net = totals_of(lines)
    db.execute(
        documents.update().where(documents.c.id == i).values(
            client_id=b.client_id, lead_id=b.lead_id if kind == "quotation" else None, enquiry_id=b.enquiry_id, project_id=b.project_id,
            parent_id=b.parent_id if kind == "invoice" else None, inv_type=b.inv_type if kind == "invoice" else None,
            title=b.title, reference=b.reference, due_date=b.due_date, notes=b.notes, terms=terms_text(db, kind, b),
            bill_to=bill_to_for(db, b.client_id, b.lead_id if kind == "quotation" else None),
            subtotal=gross, discount_total=disc, total=net, amount_due=net, updated_at=now(), version=documents.c.version + 1,
        )
    )
    save_lines(db, i, lines)
    if kind == "invoice":
        cp = L.customer_for_client(db, b.client_id)
        prior, apply, due = figures(db, doc_row(db, i), net, cp, b.advance_apply)
        db.execute(documents.update().where(documents.c.id == i).values(counterparty_id=cp, prior_billed=prior, advance_applied=apply, amount_due=due))
    devent(db, u, i, "draft.updated", "Draft updated")
    return {"id": i, "version": d["version"] + 1}


@router.post("/quotations", status_code=201)
def create_quotation(b: bm.DocIn, request: Request):
    return write(request, b, lambda db, u: create_doc(db, u, "quotation", b), seat_required=False)


@router.put("/quotations/{i:int}")
def edit_quotation(i: int, b: bm.DocIn, request: Request):
    return write(request, b, lambda db, u: edit_doc(db, u, i, "quotation", b), seat_required=False, keyed=False)


@router.post("/invoices", status_code=201)
def create_invoice(b: bm.DocIn, request: Request):
    return write(request, b, lambda db, u: create_doc(db, u, "invoice", b))


@router.put("/invoices/{i:int}")
def edit_invoice(i: int, b: bm.DocIn, request: Request):
    return write(request, b, lambda db, u: edit_doc(db, u, i, "invoice", b), keyed=False)


@router.delete("/documents/{i:int}")
def discard_draft(i: int, request: Request):
    def run(db, u):
        d = doc_row(db, i, lock=True)
        if d["status"] != "draft" or d["kind"] not in ("quotation", "invoice"):
            fail(409, "Only drafts can be discarded")
        if d["created_by"] != u["id"] and not u["canWriteFinance"]:
            fail(403, "Only the author or the finance founder can discard this draft")
        if d["kind"] == "invoice" and not u["canWriteFinance"]:
            fail(403, "Only the finance founder can discard invoices")
        db.execute(document_lines.delete().where(document_lines.c.document_id == i))
        # History is append-only, so the draft is kept as a voided shell that lists hide.
        db.execute(documents.update().where(documents.c.id == i).values(status="void", closed_reason="Draft discarded", updated_at=now()))
        devent(db, u, i, "draft.discarded", "Draft discarded")
        return {"ok": True}

    return write(request, {"id": i}, run, seat_required=False, keyed=False)


# ---------- quotation workflow ----------


def family_accepted(db, d):
    """One binding agreement per quotation family: nothing more is issued or revised once one is accepted."""
    db.execute(select(documents.c.id).where(documents.c.group_id == d["group_id"]).with_for_update()).all()
    accepted = db.scalar(
        select(documents.c.number).where(documents.c.group_id == d["group_id"], documents.c.status == "accepted", documents.c.id != d["id"])
    )
    if accepted:
        fail(409, f"Quotation {accepted} was already accepted. Agree a change of scope as a new quotation.")


def issue_quotation(db, u, d, b):
    lines = doc_lines(db, d["id"])
    if not lines:
        fail(422, "Add at least one line")
    issue = b.date or today()
    if issue > today():
        fail(422, "A quotation cannot be dated in the future")
    p = profile(db)
    due = d["due_date"] or issue + timedelta(days=p["quote_valid_days"])
    if due < issue:
        fail(422, "The validity date cannot be before the quotation date")
    family_accepted(db, d)
    check_project_party(db, d["project_id"], d["client_id"], d["lead_id"])
    root = doc_row(db, d["group_id"])
    base = root["number"] or next_doc_number(db, "quotation", issue)
    number = base if d["id"] == d["group_id"] else f"{base}-R{d['revision']}"
    d = dict(d, number=number, issue_date=issue, due_date=due)
    snap = build_snapshot(db, d, lines, number=number, extra=dict(profile=p, **draft_extra(db, d)))
    db.execute(documents.update().where(documents.c.group_id == d["group_id"], documents.c.status == "issued", documents.c.id != d["id"]).values(status="superseded", updated_at=now()))
    db.execute(
        documents.update().where(documents.c.id == d["id"]).values(
            number=number, status="issued", issue_date=issue, due_date=due, snapshot=jsonable_encoder(snap),
            snapshot_hash=issue_digest(db, snap), issued_by=u["id"], issued_at=now(), updated_at=now(), version=documents.c.version + 1,
        )
    )
    if d["lead_id"]:
        crm_event(db, u, "quotation.issued", f"Quotation {number} issued for AED {s(d['total'])}", lead_id=d["lead_id"], client_id=d["client_id"])
    devent(db, u, d["id"], "issued", f"Issued as {number}")
    audit(db, u, "quotation.issued")
    return {"id": d["id"], "number": number}


@router.post("/quotations/{i:int}/issue", status_code=201)
def api_issue_quotation(i: int, b: bm.IssueIn, request: Request):
    def run(db, u):
        d = doc_row(db, i, "quotation", lock=True)
        if d["status"] != "draft":
            fail(409, "This quotation was already issued")
        if b.version is not None and d["version"] != b.version:
            fail(409, "This record changed. Refresh before saving.")
        return issue_quotation(db, u, d, b)

    return write(request, [i, b], run)


def ensure_client(db, u, d):
    """Accepting a lead's quotation converts the lead: it becomes a client and the lead is Won."""
    if d["client_id"]:
        return d["client_id"]
    lead = db.execute(select(leads).where(leads.c.id == d["lead_id"]).with_for_update()).mappings().first() if d["lead_id"] else None
    if lead is None:
        fail(409, "The quotation has no client or lead to accept for")
    cid = lead["client_id"] or db.scalar(select(clients.c.id).where(clients.c.name == lead["name"]).limit(1))
    if not cid:
        cid = insert(db, clients, name=lead["name"], kind="Company", status="Active", email=lead["email"], phone=lead["phone"])
        crm_event(db, u, "client.created", lead["name"], client_id=cid)
    if lead["stage"] not in ("Won", "Lost"):
        touch(db, lead["id"], stage="Won", client_id=cid, won_at=now(), stage_changed_at=now())
        db.execute(
            followups.update()
            .where(followups.c.lead_id == lead["id"], followups.c.done == False, followups.c.subject == "Lead follow-up", followups.c.enquiry_id.is_(None))
            .values(done=True)
        )
        crm_event(db, u, "lead.won", "Won through accepted quotation " + (d["number"] or ""), lead_id=lead["id"], client_id=cid)
    elif not lead["client_id"]:
        touch(db, lead["id"], client_id=cid)
    db.execute(documents.update().where(documents.c.group_id == d["group_id"]).values(client_id=cid))
    return cid


@router.post("/quotations/{i:int}/accept", status_code=201)
def accept_quotation(i: int, b: bm.AcceptIn, request: Request):
    def run(db, u):
        from . import projects as P

        d = doc_row(db, i, "quotation", lock=True)
        if d["status"] != "issued":
            fail(409, "Only an issued, current quotation can be accepted")
        if b.accepted_on > today():
            fail(422, "The acceptance date cannot be in the future")
        if b.accepted_on < d["issue_date"]:
            fail(422, "The acceptance date cannot be before the quotation date")
        family_accepted(db, d)
        cid = ensure_client(db, u, d)
        values = dict(
            status="accepted", accepted_by_name=b.accepted_by_name, accepted_on=b.accepted_on, accepted_note=b.note,
            accepted_user=u["id"], client_id=cid, updated_at=now(), version=documents.c.version + 1,
        )
        pid = d["project_id"]
        check_project_party(db, pid, cid, d["lead_id"])
        if b.create_project and not pid:
            name = b.project_name or d["title"] or f"Project for {(d['bill_to'] or {}).get('name', 'client')}"
            pid = insert(
                db, projects, name=name[:180], client_id=cid, lead_id=d["lead_id"], owner_id=u["id"],
                description=f"Created from accepted quotation {d['number']}", status="Planning", priority="Normal", budget=q(d["total"]),
                created_by=u["id"], created_at=now(), updated_at=now(),
            )
            P.pevent(db, u, pid, "project.created", f"Created from accepted quotation {d['number']}")
            P.add_member(db, u, pid, u["id"], "Project lead", quiet=True)
            values["project_id"] = pid
        db.execute(documents.update().where(documents.c.id == i).values(**values))
        for draft_id in db.scalars(select(documents.c.id).where(documents.c.group_id == d["group_id"], documents.c.status == "draft")).all():
            db.execute(documents.update().where(documents.c.id == draft_id).values(status="void", closed_reason="Superseded by acceptance", updated_at=now()))
            devent(db, u, draft_id, "draft.discarded", f"Pending revision closed: {d['number']} was accepted")
        if d["lead_id"]:
            crm_event(db, u, "quotation.accepted", f"Quotation {d['number']} accepted by {b.accepted_by_name}", lead_id=d["lead_id"], client_id=cid)
        devent(db, u, i, "accepted", f"Accepted by {b.accepted_by_name} on {fmt(b.accepted_on)}")
        audit(db, u, "quotation.accepted")
        return {"id": i, "client_id": cid, "project_id": pid}

    return write(request, [i, b], run)


@router.post("/quotations/{i:int}/reject", status_code=201)
def reject_quotation(i: int, b: bm.RejectIn, request: Request):
    def run(db, u):
        d = doc_row(db, i, "quotation", lock=True)
        if d["status"] != "issued":
            fail(409, "Only an issued quotation can be declined")
        db.execute(documents.update().where(documents.c.id == i).values(status="rejected", closed_reason=b.reason, updated_at=now(), version=documents.c.version + 1))
        if d["lead_id"]:
            crm_event(db, u, "quotation.rejected", f"Quotation {d['number']} declined: {b.reason}", lead_id=d["lead_id"], client_id=d["client_id"])
        devent(db, u, i, "rejected", "Declined: " + b.reason)
        audit(db, u, "quotation.rejected")
        return {"id": i}

    return write(request, [i, b], run)


@router.post("/quotations/{i:int}/revise", status_code=201)
def revise_quotation(i: int, request: Request):
    def run(db, u):
        d = doc_row(db, i, "quotation", lock=True)
        if d["status"] not in ("issued", "rejected"):
            fail(409, "Only a current issued or declined quotation can be revised")
        family_accepted(db, d)
        if db.scalar(select(documents.c.id).where(documents.c.group_id == d["group_id"], documents.c.status == "draft")):
            fail(409, "A draft revision already exists")
        newest = db.scalar(select(func.max(documents.c.revision)).where(documents.c.group_id == d["group_id"]))
        n = insert(
            db, documents, kind="quotation", status="draft", group_id=d["group_id"], revision=newest + 1, client_id=d["client_id"],
            lead_id=d["lead_id"], enquiry_id=d["enquiry_id"], project_id=d["project_id"], title=d["title"], reference=d["reference"],
            notes=d["notes"], terms=d["terms"], bill_to=d["bill_to"], subtotal=d["subtotal"], discount_total=d["discount_total"],
            total=d["total"], amount_due=d["total"], created_by=u["id"], created_at=now(), updated_at=now(),
        )
        for l in new_lines(doc_lines(db, i)):
            insert(db, document_lines, document_id=n, **l)
        devent(db, u, n, "draft.created", f"Revision {newest + 1} drafted from {d['number']}")
        return {"id": n, "revision": newest + 1}

    return write(request, [i], run, seat_required=False)


# ---------- invoices ----------


def final_exists(db, d):
    return bool(
        db.scalar(
            select(documents.c.id).where(
                documents.c.parent_id == d["parent_id"], documents.c.kind == "invoice", documents.c.inv_type == "final",
                documents.c.status == "issued", documents.c.id != d["id"],
            )
        )
    )


def statutory_gate(p, issue):
    """Production invoicing needs the founders' recorded tax-policy reference and cutover date.

    The policy itself is not decided here; this only refuses to issue tax documents before one
    is recorded, and before the cutover date (earlier history belongs to the previous books)."""
    if not PRODUCTION:
        return
    if not p["tax_policy_ref"] or not p["cutover_date"]:
        fail(409, "Record the accountant-approved tax policy reference and the cutover date in the company profile before issuing invoices")
    if issue < p["cutover_date"]:
        fail(422, "The invoice date is before the MASARA OS cutover date")


def issue_invoice(db, u, d, b):
    lines = doc_lines(db, d["id"])
    if not lines:
        fail(422, "Add at least one line")
    if not d["client_id"]:
        fail(422, "Choose the client to invoice")
    p = profile(db)
    issue = b.date or today()
    due = d["due_date"] or issue + timedelta(days=p["payment_terms_days"])
    if due < issue:
        fail(422, "The due date cannot be before the invoice date")
    statutory_gate(p, issue)
    cp = L.customer_for_client(db, d["client_id"])
    net = q(d["total"])
    if d["parent_id"]:
        parent = doc_row(db, d["parent_id"], "quotation")
        if parent["status"] != "accepted":
            fail(409, "The quotation is no longer accepted")
        if d["inv_type"] == "final":
            if final_exists(db, d):
                fail(409, "A final invoice was already issued for this quotation")
            if net != q(parent["total"]):
                fail(
                    409,
                    f"A final invoice restates the accepted quotation total of AED {s(parent['total'])} "
                    f"(this draft totals AED {s(net)}). Earlier invoices and advances are deducted automatically. "
                    "Agree any change of scope as a new quotation.",
                )
        elif final_exists(db, d):
            fail(409, "A final invoice was already issued for this quotation")
        if issue < parent["accepted_on"]:
            fail(409, "An invoice cannot predate acceptance of its quotation")
    check_project_party(db, d["project_id"], d["client_id"])
    prior, apply, due_amount = figures(db, d, net, cp, q(d["advance_applied"]), issue)
    if d["inv_type"] in ("milestone", "final") and (prior, apply) != (q(d["prior_billed"]), q(d["advance_applied"])):
        fail(409, f"Billing on this quotation or the customer's advance changed since the draft was saved: on {fmt(issue)} "
                  f"AED {s(prior)} was billed earlier and AED {s(apply)} of advance applies (the draft shows "
                  f"AED {s(d['prior_billed'])} and AED {s(d['advance_applied'])}). Open and save the draft to review the new figures.")
    revenue = net - prior
    adv, ar, rev = L.control_account(db, "advance"), L.control_account(db, "receivable"), L.by_code(db, "4000")
    number = next_doc_number(db, "invoice", issue)
    memo, pid = f"Invoice {number}", d["project_id"]
    if d["inv_type"] == "advance":
        rows_ = [
            Line(ar["id"], debit=net, counterparty_id=cp, project_id=pid, due_date=due, memo=memo),
            Line(adv["id"], credit=net, counterparty_id=cp, project_id=pid, memo=memo + " (advance)"),
        ]
    else:
        rows_ = []
        if due_amount > 0:
            rows_.append(Line(ar["id"], debit=due_amount, counterparty_id=cp, project_id=pid, due_date=due, memo=memo))
        if apply > 0:
            rows_.append(Line(adv["id"], debit=apply, counterparty_id=cp, project_id=pid, memo=memo + " (advance applied)"))
        rows_.append(Line(rev["id"], credit=revenue, counterparty_id=cp, project_id=pid, memo=memo))
    ev = L.post(
        db, u, "income", issue, rows_, description=f"{memo} · {(d['bill_to'] or {}).get('name', '')}", reference=number,
        dedupe_base=f"invoice|{number}", counterparty_id=cp, project_id=pid, treatment="receivable", due_date=due,
        source=("invoice", d["id"]), payload=dict(document=d["id"], type=d["inv_type"]),
    )
    if apply > 0:
        family, deposits = advance_pools(db, d["parent_id"], cp, issue)
        L.consume_advance(db, u, ev["id"], family + deposits, issue)
    d = dict(d, number=number, issue_date=issue, due_date=due, prior_billed=prior, advance_applied=apply, amount_due=due_amount, counterparty_id=cp)
    snap = build_snapshot(db, d, lines, number=number, extra=dict(profile=p, **draft_extra(db, d)))
    db.execute(
        documents.update().where(documents.c.id == d["id"]).values(
            number=number, status="issued", issue_date=issue, due_date=due, prior_billed=prior, advance_applied=apply,
            amount_due=due_amount, counterparty_id=cp, snapshot=jsonable_encoder(snap), snapshot_hash=issue_digest(db, snap),
            event_id=ev["id"], issued_by=u["id"], issued_at=now(), updated_at=now(), version=documents.c.version + 1,
        )
    )
    if d["parent_id"] and any(row.used > parent["total"] for row in family_usage(db, parent["id"]) if row.day_ >= issue):
        fail(409, f"Billing would exceed the accepted total of AED {s(parent['total'])} on {parent['number']}")
    devent(db, u, d["id"], "issued", f"Issued as {number} (posted {ev['number']})")
    audit(db, u, "invoice.issued")
    return {"id": d["id"], "number": number, "event": ev["number"], "amount_due": s(due_amount)}


@router.post("/invoices/{i:int}/issue", status_code=201)
def api_issue_invoice(i: int, b: bm.IssueIn, request: Request):
    def run(db, u):
        d = doc_row(db, i, "invoice", lock=True)
        if d["status"] != "draft":
            fail(409, "This invoice was already issued")
        if b.version is not None and d["version"] != b.version:
            fail(409, "This record changed. Refresh before saving.")
        return issue_invoice(db, u, d, b)

    return write(request, [i, b], run)


@router.post("/invoices/{i:int}/void", status_code=201)
def void_invoice(i: int, b: bm.VoidIn, request: Request):
    def run(db, u):
        d = doc_row(db, i, "invoice", lock=True)
        if d["status"] != "issued":
            fail(409, "Only an issued invoice can be voided")
        if db.scalar(select(documents.c.id).where(documents.c.parent_id == i, documents.c.kind == "credit_note", documents.c.status == "issued")):
            fail(409, "Credit notes exist against this invoice. Credit the remainder instead of voiding it.")
        ev = L.reverse(db, u, d["event_id"], b.date, b.reason)
        db.execute(documents.update().where(documents.c.id == i).values(status="void", closed_reason=b.reason, updated_at=now(), version=documents.c.version + 1))
        devent(db, u, i, "void", f"Voided: {b.reason} (reversal {ev['number']})")
        audit(db, u, "invoice.voided")
        return {"id": i, "reversal": ev["number"]}

    return write(request, [i, b], run, fresh=True)


# ---------- payments ----------


def party_for(db, b):
    party = L.resolve_customer(db, b.client_id, b.counterparty_id)
    if party:
        return party["id"], party["client_id"]
    fail(422, "Choose the customer who paid")


@router.post("/payments", status_code=201)
def record_payment(b: bm.PaymentIn, request: Request):
    def run(db, u):
        cp_id, client_id = party_for(db, b)
        cp = L.counterparty(db, cp_id, "customer")
        cash = L.cash_account(db, b.cash_account_id)
        total_alloc = sum((a.amount for a in b.allocations), ZERO)
        if total_alloc > b.amount:
            fail(422, "Allocations exceed the amount received")
        if len({a.document_id for a in b.allocations}) != len(b.allocations):
            fail(422, "List each invoice once")
        targets = {}
        for a in b.allocations:
            inv = doc_row(db, a.document_id, "invoice", lock=True)
            if inv["status"] != "issued" or inv["counterparty_id"] != cp_id:
                fail(422, "Allocate only to this customer's issued invoices")
            if b.date < inv["issue_date"]:
                fail(422, f"The payment cannot be dated before invoice {inv['number']}")
            line = ar_line(db, inv["event_id"])
            left = q(L.residual(db, line["id"])) if line else ZERO
            if a.amount > left:
                fail(409, f"Only AED {s(left)} is outstanding on {inv['number']}")
            targets[a.document_id] = (inv, line)
        excess = b.amount - total_alloc
        ar, adv = L.control_account(db, "receivable"), L.control_account(db, "advance")
        rows_ = [Line(cash["id"], debit=b.amount, counterparty_id=cp_id, memo=b.note or "Customer payment")]
        if total_alloc > 0:
            rows_.append(Line(ar["id"], credit=total_alloc, counterparty_id=cp_id, memo="Payment received"))
        if excess > 0:
            rows_.append(Line(adv["id"], credit=excess, counterparty_id=cp_id, memo="Advance received"))
        number = next_doc_number(db, "receipt", b.date)
        ev = L.post(
            db, u, "receipt", b.date, rows_, description=f"Payment {number} · {cp['name']}", reference=b.reference or number,
            dedupe_base=f"receipt|acct{cash['id']}|{b.reference}" if b.reference else None,
            counterparty_id=cp_id, cash_account_id=cash["id"], treatment="received", payload=jsonable_encoder(b),
            bank_reference=b.reference or "",
        )
        pid = insert(
            db, payments, number=number, counterparty_id=cp_id, client_id=client_id, cash_account_id=cash["id"], amount=b.amount,
            effective_date=b.date, method=b.method, reference=b.reference, note=b.note, event_id=ev["id"], advance_amount=excess,
            created_by=u["id"], created_at=now(),
        )
        own = next((l for l in L.entry_lines(db, ev["id"]) if l["control"] == "receivable"), None)
        applied = []
        for a in b.allocations:
            inv, line = targets[a.document_id]
            sid = L.settle(db, u, line["id"], own["id"], a.amount, b.date, ev["id"])
            insert(db, payment_allocations, payment_id=pid, document_id=inv["id"], amount=a.amount, settlement_id=sid)
            remaining = L.residual(db, line["id"])
            label = (inv["title"] or ((inv["inv_type"] or "").title() + " invoice")).strip()
            applied.append(dict(number=inv["number"], title=f"{label} · balance after this payment AED {docrender.money(remaining)}", amount=s(a.amount)))
        if excess > 0:
            applied.append(dict(number="Customer advance", title="Held until applied to a future invoice", amount=s(excess)))
        bill = bill_to_for(db, client_id, None) if client_id else dict(name=cp["name"], lines=[x for x in (cp["email"],) if x])
        p = profile(db)
        rd = dict(kind="receipt", number=number, issue_date=b.date, bill_to=bill, revision=1, notes=b.note)
        snap = build_snapshot(db, rd, [], number=number, extra=dict(profile=p, method=b.method, reference=b.reference, amount=s(b.amount), applied=applied, note=b.note))
        rid = insert(
            db, documents, kind="receipt", number=number, status="issued", client_id=client_id, counterparty_id=cp_id, title="Payment receipt",
            reference=b.reference, issue_date=b.date, subtotal=b.amount, total=b.amount, amount_due=ZERO, notes=b.note, terms="", bill_to=bill,
            snapshot=jsonable_encoder(snap), snapshot_hash=issue_digest(db, snap), payment_id=pid, issued_by=u["id"], issued_at=now(),
            created_by=u["id"], created_at=now(), updated_at=now(),
        )
        for a in b.allocations:
            devent(db, u, a.document_id, "payment", f"Payment {number} of AED {s(a.amount)} received")
        devent(db, u, rid, "issued", f"Receipt {number} issued (posted {ev['number']})")
        audit(db, u, "payment.received")
        return dict(id=pid, number=number, receipt_id=rid, event=ev["number"], allocated=s(total_alloc), advance=s(excess))

    return write(request, b, run)


@router.get("/payments")
def list_payments(client_id: int | None = None, start: date | None = None, end: date | None = None, ctx=Depends(reader)):
    db, u = ctx
    stmt = select(payments, counterparties.c.name.label("customer")).join(counterparties, counterparties.c.id == payments.c.counterparty_id).order_by(payments.c.id.desc())
    if client_id:
        stmt = stmt.where(payments.c.client_id == client_id)
    if start:
        stmt = stmt.where(payments.c.effective_date >= start)
    if end:
        stmt = stmt.where(payments.c.effective_date <= end)
    result = []
    for r in db.execute(stmt).mappings():
        row = out(r)
        row["reversed"] = bool(db.scalar(select(events.c.id).where(events.c.reverses == r["event_id"])))
        row["receipt_id"] = db.scalar(select(documents.c.id).where(documents.c.payment_id == r["id"], documents.c.kind == "receipt"))
        result.append(row)
    return result


@router.post("/payments/{i:int}/reverse", status_code=201)
def reverse_payment(i: int, b: bm.VoidIn, request: Request):
    def run(db, u):
        pm = db.execute(select(payments).where(payments.c.id == i)).mappings().first()
        if pm is None:
            fail(404, "Record not found")
        ev = L.reverse(db, u, pm["event_id"], b.date, b.reason)
        rid = db.scalar(select(documents.c.id).where(documents.c.payment_id == i, documents.c.kind == "receipt"))
        if rid:
            db.execute(documents.update().where(documents.c.id == rid).values(status="void", closed_reason=b.reason, updated_at=now()))
            devent(db, u, rid, "void", f"Payment reversed: {b.reason}")
        for a in db.execute(select(payment_allocations).where(payment_allocations.c.payment_id == i)).mappings():
            devent(db, u, a["document_id"], "payment.reversed", f"Payment {pm['number']} reversed: {b.reason}")
        audit(db, u, "payment.reversed")
        return {"id": i, "reversal": ev["number"]}

    return write(request, [i, b], run, fresh=True)


# ---------- credit notes ----------


def credit_line(db, cn):
    return next((l for l in L.entry_lines(db, cn["event_id"]) if l["control"] == "receivable" and l["credit"] > 0), None)


@router.post("/credit-notes", status_code=201)
def create_credit_note(b: bm.CreditIn, request: Request):
    def run(db, u):
        inv = doc_row(db, b.invoice_id, "invoice", lock=True)
        if inv["status"] != "issued":
            fail(409, "Credit notes apply to issued invoices")
        if b.date < inv["issue_date"]:
            fail(422, "A credit note cannot be dated before its invoice")
        lines = calc_lines(b.lines)
        gross, disc, net = totals_of(lines)
        if net <= 0:
            fail(422, "The credit must be greater than zero")
        already = credited_total(db, inv["id"])
        creditable = q(inv["total"]) - already - (ZERO if inv["inv_type"] == "advance" else q(inv["prior_billed"]))
        if net > creditable:
            fail(409, f"At most AED {s(max(creditable, ZERO))} can still be credited on {inv['number']}")
        cp = inv["counterparty_id"]
        own_advance = None
        if inv["inv_type"] == "advance":
            # Only this advance's own unapplied, unrecognized amount can be credited back to the customer.
            own_advance = next((l for l in L.entry_lines(db, inv["event_id"]) if l["control"] == "advance" and l["credit"] > 0), None)
            unearned = L.capacity(db, own_advance["id"], b.date) if own_advance else ZERO
            if net > unearned:
                fail(
                    409,
                    f"Only AED {s(max(unearned, ZERO))} of this advance is still unearned. The earned part was applied to an invoice; "
                    "credit that invoice instead.",
                )
        ar = L.control_account(db, "receivable")
        credit_account = L.control_account(db, "advance") if inv["inv_type"] == "advance" else L.by_code(db, "4000")
        number = next_doc_number(db, "credit_note", b.date)
        d = dict(kind="credit_note", revision=1, bill_to=inv["bill_to"], issue_date=b.date, closed_reason=b.reason, notes="")
        snap = build_snapshot(db, d, lines, number=number, extra=dict(parent_number=inv["number"]))
        i = insert(
            db, documents, kind="credit_note", number=number, status="draft", client_id=inv["client_id"], counterparty_id=cp,
            project_id=inv["project_id"], parent_id=inv["id"], title="Credit note", reference=inv["number"], issue_date=b.date,
            subtotal=gross, discount_total=disc, total=net, amount_due=ZERO, notes="", terms="", closed_reason=b.reason,
            bill_to=inv["bill_to"], snapshot=jsonable_encoder(snap), snapshot_hash=issue_digest(db, snap),
            issued_by=u["id"], issued_at=now(), created_by=u["id"], created_at=now(), updated_at=now(),
        )
        save_lines(db, i, lines)
        ev = L.post(
            db, u, "journal", b.date,
            [
                Line(credit_account["id"], debit=net, counterparty_id=cp, project_id=inv["project_id"], memo=f"Credit note {number}"),
                Line(ar["id"], credit=net, counterparty_id=cp, project_id=inv["project_id"], memo=f"Credit note {number}"),
            ],
            description=f"Credit note {number} against {inv['number']}", reference=number, dedupe_base=f"creditnote|{number}",
            counterparty_id=cp, project_id=inv["project_id"], treatment="credit_note", source=("credit_note", i), payload=dict(invoice=inv["id"], reason=b.reason),
        )
        if own_advance:
            L.consume_advance(db, u, ev["id"], [(own_advance["id"], net)], b.date)
        own = next(l for l in L.entry_lines(db, ev["id"]) if l["control"] == "receivable")
        line = ar_line(db, inv["event_id"])
        left = q(L.residual(db, line["id"])) if line else ZERO
        applied_now = min(net, left)
        if applied_now > 0:
            L.settle(db, u, line["id"], own["id"], applied_now, max(b.date, inv["issue_date"]), ev["id"])
        db.execute(documents.update().where(documents.c.id == i).values(status="issued", event_id=ev["id"]))
        devent(db, u, i, "issued", f"Credit note {number} issued (posted {ev['number']})")
        devent(db, u, inv["id"], "credited", f"Credit note {number} for AED {s(net)}: {b.reason}")
        audit(db, u, "credit_note.issued")
        return dict(id=i, number=number, event=ev["number"], applied=s(applied_now), unapplied=s(net - applied_now))

    return write(request, b, run)


@router.post("/credit-notes/{i:int}/apply", status_code=201)
def apply_credit(i: int, b: bm.ApplyCreditIn, request: Request):
    def run(db, u):
        cn = doc_row(db, i, "credit_note", lock=True)
        inv = doc_row(db, b.invoice_id, "invoice", lock=True)
        if inv["status"] != "issued" or inv["counterparty_id"] != cn["counterparty_id"]:
            fail(422, "Apply the credit to this customer's issued invoice")
        cl, il = credit_line(db, cn), ar_line(db, inv["event_id"])
        if il is None:
            fail(409, "That invoice has nothing outstanding")
        sid = L.settle(db, u, il["id"], cl["id"], b.amount, b.date)
        devent(db, u, cn["id"], "applied", f"AED {s(b.amount)} applied to {inv['number']}")
        devent(db, u, inv["id"], "credit.applied", f"Credit {cn['number']} of AED {s(b.amount)} applied")
        audit(db, u, "credit_note.applied")
        return {"settlement": sid}

    return write(request, [i, b], run)


@router.post("/credit-notes/{i:int}/refund", status_code=201)
def refund_credit(i: int, b: bm.RefundIn, request: Request):
    def run(db, u):
        cn = doc_row(db, i, "credit_note", lock=True)
        cash = L.cash_account(db, b.cash_account_id)
        cl = credit_line(db, cn)
        left = q(L.residual(db, cl["id"]))
        if b.amount > left:
            fail(409, f"Only AED {s(left)} of this credit is unapplied")
        count = db.scalar(select(func.count()).select_from(events).where(events.c.reference == cn["number"], events.c.kind == "payment")) or 0
        ev = L.post(
            db, u, "payment", b.date,
            [
                Line(L.control_account(db, "receivable")["id"], debit=b.amount, counterparty_id=cn["counterparty_id"], memo=f"Refund against {cn['number']}"),
                Line(cash["id"], credit=b.amount, counterparty_id=cn["counterparty_id"], memo=f"Refund against {cn['number']}"),
            ],
            description=f"Refund of credit {cn['number']}", reference=cn["number"], dedupe_base=f"refund|{cn['number']}|{count + 1}",
            counterparty_id=cn["counterparty_id"], cash_account_id=cash["id"], treatment="refund",
            bank_reference=f"{cn['number']} refund {count + 1}",
        )
        own = next(l for l in L.entry_lines(db, ev["id"]) if l["control"] == "receivable")
        L.settle(db, u, own["id"], cl["id"], b.amount, max(b.date, cn["issue_date"]), ev["id"])
        devent(db, u, cn["id"], "refunded", f"AED {s(b.amount)} refunded (posted {ev['number']})")
        audit(db, u, "credit_note.refunded")
        return {"event": ev["number"]}

    return write(request, [i, b], run)


# ---------- helpers for the interface ----------


@router.get("/plan/{i:int}")
def plan(i: int, ctx=Depends(reader)):
    db, u = ctx
    return billing_plan(db, doc_row(db, i, "quotation"))


@router.get("/customers/{client_id:int}/advance")
def customer_advance(client_id: int, ctx=Depends(reader)):
    db, u = ctx
    cp = db.scalar(select(counterparties.c.id).where(counterparties.c.client_id == client_id))
    return {"advance": s(L.advance_balance(db, cp)) if cp else "0.00"}
