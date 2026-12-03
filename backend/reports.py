"""Phase 6 reports and integration: one catalogue of reports, exports, timelines, search and alerts.

Every report is computed from MySQL records and reuses the calculations of the module that owns
the data (ledger statements, CRM, projects, subscriptions, billing documents). This module only
joins and presents them; it never posts. A report is a dict::

    {key, title, group, period, summary: [{label, value, kind, note}],
     sections: [{title, header, rows, numeric}], notes: [...]}

Amounts are plain decimal strings in AED. Dates are Asia/Dubai calendar dates.
Distinctions the reports keep (see docs/archive/reports/PHASE_6_COMPLETION.md):

* Pipeline estimates are lead values; project budgets are planning figures; both are never revenue.
* Invoiced is billed, including advances; recognized revenue is the ledger's income accounts;
  cash receipts are bank and cash inflows.
"""

import csv
import hashlib
import json
import secrets
import io
import re
import zipfile
from datetime import date, datetime, timedelta
from decimal import Decimal
from xml.sax.saxutils import escape
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import and_, func, or_, select
from migrations.runtime_v7 import (
    clients,
    counterparties,
    crm_events,
    document_events,
    documents,
    expense_requests,
    followups,
    leads,
    meetings,
    events,
    payments,
    project_events,
    projects,
    subscriptions,
    tasks,
    time_entries,
    updates,
)
from .config import PREFIX
from .crm import csv_response, fail, now, out, safe_cell, today
from .schema import users
from .security import record
from . import billing as B
from . import crm_models as cm
from . import docrender
from . import finance as F
from . import ledger as L
from . import projects as P
from .finance import reader
from .ledger import ZERO, q, s

router = APIRouter(prefix=PREFIX + "/reports")

CATALOG = [
    dict(key="financial-overview", group="Financial", title="Financial overview", needs="range",
         about="Invoiced, recognized revenue, cash received, expenses, profit and receivables for a period."),
    dict(key="profit-and-loss", group="Financial", title="Profit and loss", needs="range", about="Income, direct costs and expenses from posted journals."),
    dict(key="balance-sheet", group="Financial", title="Balance sheet", needs="as_of", about="Assets, liabilities and equity as of a date."),
    dict(key="cash-flow", group="Financial", title="Cash flow", needs="range", about="Direct method, excluding internal transfers."),
    dict(key="trial-balance", group="Financial", title="Trial balance", needs="range", about="Opening, movement and closing balances per account."),
    dict(key="revenue-recognition", group="Financial", title="Invoiced, recognized revenue and cash", needs="range",
         about="Billing, revenue recognition and cash receipts side by side, month by month."),
    dict(key="expense-breakdown", group="Financial", title="Expenses by category", needs="range", about="Posted expenses by category."),
    dict(key="project-profitability", group="Financial", title="Project profitability", needs="range",
         about="Budget, quoted, invoiced, recognized revenue, costs and margin per project."),
    dict(key="pipeline-to-cash", group="Sales", title="Pipeline to cash", needs="as_of",
         about="Pipeline estimates, accepted quotations, project budgets, invoiced, recognized and received, kept distinct."),
    dict(key="sales-funnel", group="Sales", title="Sales and lead conversion", needs="range", about="Leads created, won and lost by source and owner."),
    dict(key="quotation-conversion", group="Sales", title="Quotation conversion", needs="range", about="Issued, accepted, declined and expired quotations."),
    dict(key="outstanding-invoices", group="Receivables", title="Outstanding invoices and payment aging", needs="as_of",
         about="Open invoices by due-date bucket, reconciled to the receivables ledger."),
    dict(key="payments-received", group="Receivables", title="Payments received", needs="range", about="Customer payments and receipts."),
    dict(key="aging-payables", group="Receivables", title="Payables aging", needs="as_of", about="Open supplier and claimant items by due date."),
    dict(key="founder-activity", group="Team", title="Founder activity", needs="range", about="Sales, delivery, time and finance activity per founder."),
    dict(key="weekly-productivity", group="Team", title="Weekly productivity", needs="week", about="Completed work, hours, updates and blockers for a week."),
    dict(key="subscriptions-renewals", group="Subscriptions", title="Subscriptions and renewals", needs="as_of",
         about="Estimated recurring cost and the renewal calendar. Estimates are not expenses."),
]
TITLES = {c["key"]: c for c in CATALOG}
DECIMAL = re.compile(r"-?\d+(\.\d+)?")


def utc_range(start: date, end: date):
    lo = datetime.combine(start, datetime.min.time()) - timedelta(hours=4)
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time()) - timedelta(hours=4)
    return lo, hi


def card(label, value, kind="money", note=""):
    return dict(label=label, value=value, kind=kind, note=note)


def section(title, header, rows, numeric=None):
    if numeric is None:
        numeric = [
            i for i in range(len(header))
            if rows and sum(1 for r in rows if i < len(r) and isinstance(r[i], str) and DECIMAL.fullmatch(r[i])) * 2 > len([r for r in rows if i < len(r) and r[i] not in ("", None)] or [0] * 99)
            and i > 0
        ]
    return dict(title=title, header=header, rows=[[("" if c is None else c if isinstance(c, str) else str(c)) for c in r] for r in rows], numeric=numeric)


def months_between(start: date, end: date, limit=36):
    """Calendar months clipped to the requested dates. Longer ranges are refused, never truncated."""
    if (end.year - start.year) * 12 + end.month - start.month + 1 > limit:
        fail(422, f"Monthly reports cover at most {limit} months. Choose a shorter period.")
    cursor, result = start.replace(day=1), []
    while cursor <= end:
        last = L.month_bounds(cursor)[1]
        result.append((max(cursor, start), min(last, end)))
        cursor = last + timedelta(days=1)
    return result


# ---------- billing aggregates ----------


def billed(db, start, end, column=None, inv_type=None):
    """Invoices issued in the range (including any voided later), summing ``column``.

    ``amount_due`` is the incremental billing: what the invoice newly charged, after earlier
    milestone billing and applied advances. ``total`` is the face value. Voids are reported
    separately in the month of their reversal so earlier months never change."""
    column = column if column is not None else documents.c.amount_due
    stmt = select(func.coalesce(func.sum(column), 0)).where(
        documents.c.kind == "invoice", documents.c.status.in_(("issued", "void")), documents.c.number.is_not(None),
        documents.c.event_id.is_not(None), documents.c.issue_date >= start, documents.c.issue_date <= end,
    )
    if inv_type:
        stmt = stmt.where(documents.c.inv_type == inv_type)
    return q(db.scalar(stmt))


def issued_invoices_between(db, start, end, inv_type=None):
    """Incremental billing in the range (see ``billed``)."""
    return billed(db, start, end, inv_type=inv_type)


def voided_between(db, start, end):
    """Incremental billing withdrawn by voids whose reversal is dated in the range."""
    return q(db.scalar(
        select(func.coalesce(func.sum(documents.c.amount_due), 0))
        .select_from(documents.join(events, events.c.reverses == documents.c.event_id))
        .where(documents.c.kind == "invoice", documents.c.status == "void", events.c.effective_date >= start, events.c.effective_date <= end)
    ))


def credit_notes_between(db, start, end):
    return q(db.scalar(select(func.coalesce(func.sum(documents.c.total), 0)).where(
        documents.c.kind == "credit_note", documents.c.status == "issued", documents.c.issue_date >= start, documents.c.issue_date <= end)))


def receipts_between(db, start, end):
    """Customer receipts dated in the range less receipts reversed by reversals dated in the range.

    A later reversal is reported in its own month, so an earlier month never changes."""
    received = db.scalar(select(func.coalesce(func.sum(payments.c.amount), 0)).where(
        payments.c.effective_date >= start, payments.c.effective_date <= end))
    reversed_ = db.scalar(
        select(func.coalesce(func.sum(payments.c.amount), 0))
        .select_from(payments.join(events, events.c.reverses == payments.c.event_id))
        .where(events.c.effective_date >= start, events.c.effective_date <= end))
    return q(received) - q(reversed_)


def invoice_rows(db, as_of):
    """Open invoices with ledger balances. The ledger residual of each invoice's receivable line is the truth."""
    found = []
    stmt = select(documents).where(
        documents.c.kind == "invoice", documents.c.status.in_(("issued", "void")), documents.c.event_id.is_not(None), documents.c.issue_date <= as_of
    ).order_by(documents.c.issue_date, documents.c.id)
    for d in (dict(m) for m in db.execute(stmt).mappings()):
        st = B.invoice_state(db, d, as_of)
        late = max((as_of - d["due_date"]).days, 0) if d["due_date"] and st["balance"] > 0 else 0
        bucket = "current" if late <= 0 else "1-30" if late <= 30 else "31-60" if late <= 60 else "61-90" if late <= 90 else "91+"
        found.append(dict(doc=d, state=st, late=late, bucket=bucket))
    return found


# ---------- report builders ----------


def financial_overview(db, u, p):
    start, end = p["start"], p["end"]
    pl, cf = L.profit_and_loss(db, start, end), L.cash_flow(db, start, end)
    ar = L.aging(db, "receivable", end)
    overdue = sum((Decimal(v) for k, v in ar["buckets"].items() if k != "current"), ZERO)
    adv = L.control_account(db, "advance")
    held = next((a["balance"] for a in L.account_balances(db, end) if a["id"] == adv["id"]), "0.00")
    cash = s(L.cash_balance(db, end))
    invoiced = issued_invoices_between(db, start, end) - voided_between(db, start, end)
    summary = [
        card("Invoiced", s(invoiced), note="New billing in the period (advance invoices included; prior billing, applied advances and voids deducted)"),
        card("Recognized revenue", pl["total_income"], note="Income accounts of the ledger"),
        card("Cash received", cf["operating"]["inflows"], note="Operating cash inflows"),
        card("Expenses", pl["total_expenses"]),
        card("Net profit", pl["net_profit"]),
        card("Receivables outstanding", ar["total"], note="Open invoices and other receivable items"),
        card("Overdue receivables", s(overdue)),
        card("Customer advances held", held, note="A liability until earned"),
        card("Cash and bank", cash),
    ]
    trend = L.monthly_trend(db, end, 6)
    return dict(
        summary=summary,
        sections=[section("Last six months", ["Month", "Recognized revenue (AED)", "Expenses (AED)", "Profit (AED)"], [[t["month"], t["revenue"], t["expenses"], t["profit"]] for t in trend])],
        notes=["Pipeline estimates and project budgets are excluded: they are not revenue."],
    )


def revenue_recognition(db, u, p):
    start, end = p["start"], p["end"]
    rows_, tot = [], [ZERO] * 6
    tot = [ZERO] * 9
    for a, b in months_between(start, end):
        face, inv, adv = billed(db, a, b, documents.c.total), issued_invoices_between(db, a, b), issued_invoices_between(db, a, b, "advance")
        applied, void, cn = billed(db, a, b, documents.c.advance_applied), voided_between(db, a, b), credit_notes_between(db, a, b)
        rev = Decimal(L.profit_and_loss(db, a, b)["total_income"])
        cash = Decimal(L.cash_flow(db, a, b)["operating"]["inflows"])
        rcv = receipts_between(db, a, b)
        vals = [face, inv, adv, applied, void, cn, rev, cash, rcv]
        tot = [x + y for x, y in zip(tot, vals)]
        rows_.append([a.strftime("%b %Y")] + [s(v) for v in vals])
    rows_.append(["Total"] + [s(v) for v in tot])
    head = ["Month", "Invoice face value (AED)", "New billing (AED)", "of which advances (AED)", "Advances applied (AED)", "Voided (AED)",
            "Credit notes (AED)", "Recognized revenue (AED)", "Cash inflows (AED)", "Customer receipts (AED)"]
    return dict(
        summary=[card("New billing", s(tot[1] - tot[4])), card("Recognized revenue", s(tot[6])), card("Cash inflows", s(tot[7])), card("Credit notes", s(tot[5]))],
        sections=[section("By month", head, rows_)],
        notes=[
            "Face value repeats the contract on a final invoice; new billing deducts earlier milestone billing and applied advances.",
            "Advance invoices are billed but not revenue until earned; they are held as customer advances.",
            "Recognized revenue comes from posted journals, so credit notes and voids are already reflected.",
            "Cash inflows include every operating receipt; customer receipts are the subset recorded through Billing.",
        ],
    )


def pipeline_to_cash(db, u, p):
    as_of = p["as_of"]
    open_value = q(db.scalar(select(func.coalesce(func.sum(leads.c.value), 0)).where(leads.c.archived == False, leads.c.stage.in_(cm.OPEN))))
    open_n = db.scalar(select(func.count()).select_from(leads).where(leads.c.archived == False, leads.c.stage.in_(cm.OPEN)))
    acc = db.execute(select(func.count(), func.coalesce(func.sum(documents.c.total), 0)).where(documents.c.kind == "quotation", documents.c.status == "accepted", documents.c.accepted_on <= as_of)).first()
    budgets = db.execute(select(func.count(), func.coalesce(func.sum(projects.c.budget), 0)).where(projects.c.archived == False, projects.c.status.in_(P.ACTIVE))).first()
    floor = date(2000, 1, 1)
    invoiced = issued_invoices_between(db, floor, as_of) - voided_between(db, floor, as_of) - credit_notes_between(db, floor, as_of)
    recognized = Decimal(L.profit_and_loss(db, floor, as_of)["total_income"])
    received = Decimal(L.cash_flow(db, floor, as_of)["operating"]["inflows"])
    rows_ = [
        ["Pipeline estimate", str(open_n) + " open leads", s(open_value), "Opportunity estimates. Not revenue."],
        ["Accepted quotations", str(acc[0]) + " accepted", s(acc[1]), "Agreed scope and price. Not yet billed or earned."],
        ["Project budgets", str(budgets[0]) + " active projects", s(budgets[1] or 0), "Planning figures entered on projects."],
        ["Invoiced (net of credit notes)", "", s(invoiced), "Billed to customers, including advances."],
        ["Recognized revenue", "", s(recognized), "Earned, per the ledger."],
        ["Cash received", "", s(received), "Bank and cash inflows."],
    ]
    return dict(
        summary=[card("Open pipeline estimate", s(open_value)), card("Accepted quotations", s(acc[1])), card("Invoiced", s(invoiced)), card("Recognized revenue", s(recognized)), card("Cash received", s(received))],
        sections=[section("Definitions and amounts", ["Stage", "Count", "Amount (AED)", "What it means"], rows_, numeric=[2])],
        notes=["Each line is a different thing. They are never added together."],
    )


def sales_funnel(db, u, p):
    start, end = p["start"], p["end"]
    lo, hi = utc_range(start, end)
    live = leads.c.archived == False
    created = and_(live, leads.c.created_at >= lo, leads.c.created_at < hi)

    def grouped(col):
        return db.execute(
            select(col, func.count(), func.sum(func.if_(leads.c.stage == "Won", 1, 0)), func.sum(func.if_(leads.c.stage == "Lost", 1, 0)),
                   func.coalesce(func.sum(func.if_(leads.c.stage == "Won", leads.c.value, 0)), 0), func.coalesce(func.sum(func.if_(leads.c.stage.in_(cm.OPEN), leads.c.value, 0)), 0))
            .where(created).group_by(col).order_by(func.count().desc())
        ).all()

    def table(found, label):
        return [[label(r[0]) or "Unspecified", str(r[1]), str(int(r[2] or 0)), str(int(r[3] or 0)), str(r[1] - int(r[2] or 0) - int(r[3] or 0)),
                 f"{(int(r[2] or 0) * 100 / r[1]):.1f}" if r[1] else "", s(r[4]), s(r[5])] for r in found]

    head = ["Leads created", "Won", "Lost", "Open", "Conversion %", "Won estimate (AED)", "Open estimate (AED)"]
    total = db.scalar(select(func.count()).select_from(leads).where(created))
    won = db.scalar(select(func.count()).select_from(leads).where(created, leads.c.stage == "Won"))
    lost = db.scalar(select(func.count()).select_from(leads).where(created, leads.c.stage == "Lost"))
    names = dict(db.execute(select(users.c.id, users.c.name)).all())
    stages = [[st, str(db.scalar(select(func.count()).select_from(leads).where(live, leads.c.stage == st))),
               s(db.scalar(select(func.coalesce(func.sum(leads.c.value), 0)).where(live, leads.c.stage == st)))] for st in cm.STAGES]
    return dict(
        summary=[card("Leads created", str(total), "count"), card("Won", str(won), "count"), card("Lost", str(lost), "count"),
                 card("Conversion", f"{won * 100 / total:.1f}%" if total else "n/a", "pct", "Won leads of those created in the period")],
        sections=[
            section("By source", ["Source"] + head, table(grouped(leads.c.source), lambda x: x)),
            section("By owner", ["Owner"] + head, table(grouped(leads.c.owner_id), lambda x: names.get(x, ""))),
            section("Pipeline by stage today (estimates, not revenue)", ["Stage", "Leads", "Estimate (AED)"], stages, numeric=[1, 2]),
        ],
        notes=["Conversion counts leads created in the period that are Won today. Estimates are opportunity values entered on leads."],
    )


def quotation_conversion(db, u, p):
    start, end = p["start"], p["end"]
    groups = {}
    for d in (dict(m) for m in db.execute(select(documents).where(documents.c.kind == "quotation", documents.c.number.is_not(None)).order_by(documents.c.revision)).mappings()):
        g = groups.setdefault(d["group_id"], dict(first=d, last=d, revs=[]))
        g["last"] = d
        g["revs"].append(d)
    names = dict(db.execute(select(users.c.id, users.c.name)).all())
    cl = B.party_names(db)
    t = today()
    rows_, counts, values = [], dict(issued=0, accepted=0, rejected=0, expired=0, open=0), dict(issued=ZERO, accepted=ZERO, rejected=ZERO, expired=ZERO, open=ZERO)
    days = []
    for g in groups.values():
        first, last = g["first"], g["last"]
        if not (start <= (first["issue_date"] or t) <= end):
            continue
        acc = next((r for r in g["revs"] if r["status"] == "accepted"), None)
        if acc:
            status, ref = "accepted", acc
        elif last["status"] == "rejected":
            status, ref = "rejected", last
        elif last["status"] == "draft" and len(g["revs"]) == 1:
            continue
        elif last["due_date"] and last["due_date"] < t and last["status"] == "issued":
            status, ref = "expired", last
        else:
            status, ref = "open", last
        val = q(ref["total"])
        counts["issued"] += 1
        counts[status] += 1
        values["issued"] += val
        values[status] += val
        wait = (acc["accepted_on"] - first["issue_date"]).days if acc and acc["accepted_on"] else None
        if wait is not None:
            days.append(wait)
        rows_.append([ref["number"], cl.get(ref["client_id"]) or (ref["bill_to"] or {}).get("name", ""), ref["title"], fmt_date(first["issue_date"]), status.title(), s(val), "" if wait is None else str(wait), names.get(first["created_by"], "")])
    n = counts["issued"]
    pct = lambda a, b: f"{a * 100 / b:.1f}%" if b else "n/a"
    return dict(
        summary=[card("Issued", str(n), "count"), card("Accepted", str(counts["accepted"]), "count"), card("Declined", str(counts["rejected"]), "count"),
                 card("Expired", str(counts["expired"]), "count"), card("Open", str(counts["open"]), "count"),
                 card("Conversion by count", pct(counts["accepted"], n), "pct"), card("Conversion by value", pct(values["accepted"], values["issued"]), "pct"),
                 card("Average days to accept", f"{sum(days) / len(days):.1f}" if days else "n/a", "count")],
        sections=[
            section("Quotations issued in the period", ["Number", "Client", "Title", "First issued", "Outcome", "Value (AED)", "Days to accept", "Prepared by"], rows_, numeric=[5, 6]),
            section("Outcome by value", ["Outcome", "Quotations", "Value (AED)"], [[k.title(), str(counts[k]), s(values[k])] for k in ("accepted", "open", "rejected", "expired")], numeric=[1, 2]),
        ],
        notes=["A quotation chain counts once, valued at its accepted revision (or its latest revision otherwise)."],
    )


def fmt_date(d):
    return d.isoformat() if d else ""


def outstanding_invoices(db, u, p):
    as_of = p["as_of"]
    found = [r for r in invoice_rows(db, as_of) if r["state"]["balance"] > 0]
    cl = B.party_names(db)
    pn = dict(db.execute(select(projects.c.id, projects.c.name)).all())
    buckets = {k: ZERO for k in ("current", "1-30", "31-60", "61-90", "91+")}
    rows_ = []
    for r in sorted(found, key=lambda x: (-x["late"], x["doc"]["due_date"] or date.max)):
        d, st = r["doc"], r["state"]
        buckets[r["bucket"]] += st["balance"]
        rows_.append([d["number"], cl.get(d["client_id"], ""), pn.get(d["project_id"], ""), fmt_date(d["issue_date"]), fmt_date(d["due_date"]), s(d["amount_due"]), s(st["settled"]), s(st["balance"]), str(r["late"]), r["bucket"]])
    invoice_total = sum(buckets.values(), ZERO)
    ledger = L.aging(db, "receivable", as_of)
    invoice_lines = {B.ar_line(db, r["doc"]["event_id"])["id"] for r in invoice_rows(db, as_of) if B.ar_line(db, r["doc"]["event_id"])}
    other = sum((Decimal(i["residual"]) for i in ledger["items"] if i["id"] not in invoice_lines), ZERO)
    credits = Decimal(ledger["unapplied_total"])
    ledger_net = Decimal(L.control_tie_out(db, "receivable", as_of)["ledger"])
    overdue = invoice_total - buckets["current"]
    return dict(
        summary=[card("Outstanding invoices", s(invoice_total)), card("Overdue", s(overdue)), card("Invoices open", str(len(rows_)), "count")] + [card(k, s(v)) for k, v in buckets.items()],
        sections=[
            section("Open invoices", ["Invoice", "Client", "Project", "Issued", "Due", "Amount due (AED)", "Paid or credited (AED)", "Balance (AED)", "Days overdue", "Bucket"], rows_, numeric=[5, 6, 7, 8]),
            section("Reconciliation to the receivables ledger", ["Line", "Amount (AED)"], [
                ["Open invoices (above)", s(invoice_total)], ["Other open receivable items (manual income)", s(other)],
                ["Less: unapplied customer credits", s(-credits)], ["Receivables per ledger", s(ledger_net)]], numeric=[1]),
        ],
        notes=["Balances are the ledger residual of each invoice, so payments and credit notes are already deducted.",
               "Receivables per ledger is the receivable control-account balance at the date, computed independently of the invoices."],
        tie_out=dict(invoices=s(invoice_total), other=s(other), credits=s(credits), ledger=s(ledger_net), reconciles=(invoice_total + other - credits) == ledger_net),
    )


def payments_received(db, u, p):
    start, end = p["start"], p["end"]
    rows_, total = [], ZERO
    for r in db.execute(select(payments, counterparties.c.name.label("customer")).join(counterparties, counterparties.c.id == payments.c.counterparty_id)
                        .where(payments.c.effective_date >= start, payments.c.effective_date <= end).order_by(payments.c.effective_date, payments.c.id)).mappings():
        # Reversed as at the end of the reporting range; a later reversal does not change this period.
        rev = bool(db.scalar(select(events.c.id).where(events.c.reverses == r["event_id"], events.c.effective_date <= end)))
        if not rev:
            total += q(r["amount"])
        rows_.append([r["number"], fmt_date(r["effective_date"]), r["customer"], r["method"].title(), r["reference"], s(r["amount"]), s(q(r["amount"]) - q(r["advance_amount"])), s(r["advance_amount"]), "Reversed" if rev else "Posted"])
    return dict(
        summary=[card("Received (excluding reversed)", s(total)), card("Payments", str(len(rows_)), "count")],
        sections=[section("Payments", ["Receipt", "Date", "Customer", "Method", "Reference", "Amount (AED)", "Applied to invoices (AED)", "Held as advance (AED)", "Status"], rows_, numeric=[5, 6, 7])],
    )


def project_profitability_report(db, u, p):
    start, end = p["start"], p["end"]
    ledger = {r["project_id"]: r for r in L.project_profitability(db, start, end)["rows"] if r["project_id"]}
    cl = B.party_names(db)
    rows_, totals = [], [ZERO] * 5
    for pr in db.execute(select(projects).where(projects.c.archived == False).order_by(projects.c.id)).mappings():
        led = ledger.get(pr["id"], {})
        quoted = q(db.scalar(select(func.coalesce(func.sum(documents.c.total), 0)).where(
            documents.c.kind == "quotation", documents.c.status == "accepted", documents.c.project_id == pr["id"], documents.c.accepted_on <= end)))
        # New billing as at the period: invoices issued in it (whatever their status today) less voids
        # whose reversal is dated in it, matching the revenue-recognition report.
        invoiced = q(db.scalar(select(func.coalesce(func.sum(documents.c.amount_due), 0)).where(
            documents.c.kind == "invoice", documents.c.status.in_(("issued", "void")), documents.c.event_id.is_not(None),
            documents.c.project_id == pr["id"], documents.c.issue_date >= start, documents.c.issue_date <= end)))
        invoiced -= q(db.scalar(
            select(func.coalesce(func.sum(documents.c.amount_due), 0))
            .select_from(documents.join(events, events.c.reverses == documents.c.event_id))
            .where(documents.c.kind == "invoice", documents.c.status == "void", documents.c.project_id == pr["id"],
                   events.c.effective_date >= start, events.c.effective_date <= end)))
        income, costs = Decimal(led.get("income", "0")), Decimal(led.get("costs", "0"))
        budget = q(pr["budget"]) if pr["budget"] is not None else None
        if not (income or costs or invoiced or quoted or pr["status"] in P.ACTIVE):
            continue
        margin = income - costs
        pct = f"{margin * 100 / income:.1f}" if income else ""
        rows_.append([f"{P.pref(pr['id'])} {pr['name']}", cl.get(pr["client_id"], ""), pr["status"], "" if budget is None else s(budget), s(quoted), s(invoiced), s(income), s(costs), s(margin), pct])
        totals = [a + b for a, b in zip(totals, [budget or ZERO, quoted, invoiced, income, costs])]
    rows_.append(["Total", "", "", s(totals[0]), s(totals[1]), s(totals[2]), s(totals[3]), s(totals[4]), s(totals[3] - totals[4]), ""])
    return dict(
        summary=[card("Recognized revenue", s(totals[3])), card("Costs", s(totals[4])), card("Margin", s(totals[3] - totals[4])), card("Invoiced", s(totals[2]))],
        sections=[section("Projects", ["Project", "Client", "Status", "Budget (AED)", "Quoted (AED)", "New billing (AED)", "Recognized revenue (AED)", "Costs (AED)", "Margin (AED)", "Margin %"], rows_, numeric=[3, 4, 5, 6, 7, 8, 9])],
        notes=["Budget is a planning figure and quoted is the accepted price: neither is revenue. Margin uses posted income less posted project costs."],
    )


def founder_activity(db, u, p):
    start, end = p["start"], p["end"]
    lo, hi = utc_range(start, end)
    rows_ = []
    for uid, name in db.execute(select(users.c.id, users.c.name).where(users.c.founder == True, users.c.active == True).order_by(users.c.id)).all():
        cnt = lambda stmt: str(db.scalar(stmt) or 0)
        rows_.append([
            name,
            cnt(select(func.count()).select_from(leads).where(leads.c.owner_id == uid, leads.c.created_at >= lo, leads.c.created_at < hi)),
            cnt(select(func.count()).select_from(crm_events).where(crm_events.c.actor == uid, crm_events.c.at >= lo, crm_events.c.at < hi)),
            cnt(select(func.count()).select_from(meetings).where(meetings.c.owner_id == uid, meetings.c.at >= lo, meetings.c.at < hi)),
            cnt(select(func.count()).select_from(followups).where(followups.c.owner_id == uid, followups.c.completed_at >= lo, followups.c.completed_at < hi)),
            cnt(select(func.count()).select_from(documents).where(documents.c.kind == "quotation", documents.c.created_by == uid, documents.c.created_at >= lo, documents.c.created_at < hi)),
            cnt(select(func.count()).select_from(tasks).where(tasks.c.assignee_id == uid, tasks.c.completed_at >= lo, tasks.c.completed_at < hi, tasks.c.status == P.CLOSED_TASK)),
            f"{(db.scalar(select(func.coalesce(func.sum(time_entries.c.minutes), 0)).where(time_entries.c.user_id == uid, time_entries.c.day >= start, time_entries.c.day <= end)) or 0) / 60:.1f}",
            cnt(select(func.count()).select_from(updates).where(updates.c.user_id == uid, updates.c.day >= start, updates.c.day <= end)),
            cnt(select(func.count()).select_from(expense_requests).where(expense_requests.c.claimant_id == uid, expense_requests.c.created_at >= lo, expense_requests.c.created_at < hi)),
        ])
    head = ["Founder", "Leads created", "CRM actions", "Meetings", "Follow-ups done", "Quotations drafted", "Tasks completed", "Hours logged", "Daily updates", "Expense requests"]
    return dict(summary=[card("Founders", str(len(rows_)), "count")], sections=[section("Activity in the period", head, rows_, numeric=list(range(1, 10)))])


def weekly_productivity(db, u, p):
    w = P.weekly(db, p["start"])
    people = [[r["name"], str(r["completed"]), str(r["open"]), str(r["overdue"]), f"{r['hours']:.1f}", f"{r['updates']} of {r['expected_updates']}", str(len(r["blockers"])), "; ".join(r["completed_titles"][:8])] for r in w["people"]]
    projs = [[x["name"], x["status"], str(x["completed_week"]), str(x["open"]), f"{x['hours_week']:.1f}"] for x in w["projects"]]
    t = w["totals"]
    return dict(
        summary=[card("Tasks completed", str(t["completed"]), "count"), card("Hours logged", f"{t['hours']:.1f}", "count"), card("Updates", str(t["updates"]), "count"), card("Blockers", str(t["blockers"]), "count")],
        sections=[
            section(f"Week of {w['start']}", ["Founder", "Completed", "Open", "Overdue", "Hours", "Daily updates", "Blockers", "Recently completed"], people, numeric=[1, 2, 3, 4]),
            section("Projects touched", ["Project", "Status", "Completed", "Open", "Hours"], projs, numeric=[2, 3, 4]),
        ],
        period_override=dict(start=w["start"], end=w["end"]),
    )


def subscriptions_report(db, u, p):
    found = F.subscription_rows(db)
    active = [r for r in found if r["status"] == "active"]
    rows_ = [[r["name"], r["vendor"], r["category"], r["cadence"].title(), s(r["amount"]), r["monthly_estimate"], str(r["renewal_date"]), str(r["days_left"]), r["status"].title(), r["owner"], str(r["payments"]), r["paid_total"]] for r in found]
    month = sum((Decimal(r["monthly_estimate"]) for r in active), ZERO)
    return dict(
        summary=[card("Active subscriptions", str(len(active)), "count"), card("Estimated monthly cost", s(month), note="Estimate, not an expense"), card("Estimated annual cost", s(month * 12)),
                 card("Renewing within 30 days", str(sum(1 for r in active if r["days_left"] <= 30)), "count"), card("Expensed to date", s(sum((Decimal(r["paid_total"]) for r in found), ZERO)))],
        sections=[section("Subscriptions", ["Name", "Vendor", "Category", "Cadence", "Amount (AED)", "Monthly estimate (AED)", "Renewal", "Days left", "Status", "Owner", "Expenses recorded", "Expensed to date (AED)"], rows_, numeric=[4, 5, 7, 10, 11])],
        notes=["Renewals never create expenses. A payment is recorded only after finance approval and posting."],
    )


def statement(key):
    def run(db, u, p):
        d = jsonable_encoder(F.report_data(db, key, p["start"], p["end"], p["as_of"], p.get("account_id"), p.get("project_id")))
        head, body = F.report_rows(key, d)
        extra = []
        if key == "profit-and-loss":
            extra = [card("Income", d["total_income"]), card("Expenses", d["total_expenses"]), card("Net profit", d["net_profit"])]
        elif key == "balance-sheet":
            extra = [card("Total assets", d["total_assets"]), card("Total liabilities", d["total_liabilities"]), card("Total equity", d["total_equity"]), card("Balanced", "Yes" if d["balanced"] else "No", "pct")]
        elif key == "cash-flow":
            extra = [card("Opening cash", d["opening_cash"]), card("Net change", d["net_change"]), card("Closing cash", d["closing_cash"])]
        elif key == "aging-payables":
            extra = [card("Payables outstanding", d["total"])]
        elif key == "expense-breakdown":
            extra = [card("Total expenses", d["total"])]
        notes = ["Provisional: the period is not closed." if F.provisional(db, date.fromisoformat(d.get("end") or d.get("as_of"))) else "Closed period."]
        return dict(summary=extra, sections=[section(TITLES[key]["title"], head, body)], notes=notes)

    return run


BUILDERS = {
    "financial-overview": financial_overview,
    "revenue-recognition": revenue_recognition,
    "pipeline-to-cash": pipeline_to_cash,
    "sales-funnel": sales_funnel,
    "quotation-conversion": quotation_conversion,
    "outstanding-invoices": outstanding_invoices,
    "payments-received": payments_received,
    "project-profitability": project_profitability_report,
    "founder-activity": founder_activity,
    "weekly-productivity": weekly_productivity,
    "subscriptions-renewals": subscriptions_report,
    **{k: statement(k) for k in ("profit-and-loss", "balance-sheet", "cash-flow", "trial-balance", "expense-breakdown", "aging-payables")},
}


def params(start, end, as_of, account_id=None, project_id=None):
    t = today()
    end = end or t
    start = start or end.replace(day=1)
    if start > end:
        fail(422, "Start must be on or before end")
    if (end - start).days > 3700:
        fail(422, "Choose a period of at most ten years")
    return dict(start=start, end=end, as_of=as_of or end, account_id=account_id, project_id=project_id)


def run_report(db, u, key, p):
    if key not in BUILDERS:
        fail(404, "Unknown report")
    meta = TITLES[key]
    result = BUILDERS[key](db, u, p)
    period = result.pop("period_override", None) or dict(start=p["start"].isoformat(), end=p["end"].isoformat(), as_of=p["as_of"].isoformat())
    result.setdefault("notes", [])
    result.setdefault("summary", [])
    return jsonable_encoder(dict(key=key, title=meta["title"], group=meta["group"], about=meta["about"], needs=meta["needs"], period=period, currency="AED", timezone="Asia/Dubai", generated_at=now().isoformat() + "Z", **result))


@router.get("/catalog")
def catalog(ctx=Depends(reader)):
    return CATALOG


@router.get("/run/{key}")
def run(key: str, start: date | None = None, end: date | None = None, as_of: date | None = None, account_id: int | None = None, project_id: int | None = None,
        q_: str | None = Query(None, alias="q", max_length=120), ctx=Depends(reader), snapshot: bool = True):
    db, u = ctx
    p = params(start, end, as_of, account_id, project_id)
    rep = run_report(db, u, key, p)
    if q_:
        needle = q_.lower()
        for sec in rep["sections"]:
            sec["rows"] = [r for r in sec["rows"] if any(needle in str(c).lower() for c in r)]
        rep["filtered"] = q_
    record(db, "reports.run." + key, u["id"])
    if snapshot:
        rep["snapshot"] = store_snapshot(db, u, key, p, rep)
    return rep


def store_snapshot(db, u, key, p, rep):
    from migrations.runtime_v7 import report_snapshots

    token = secrets.token_hex(16)
    body = json.dumps(rep, sort_keys=True, ensure_ascii=False)
    db.execute(report_snapshots.insert().values(
        token=token, kind=key, params=jsonable_encoder(p), data=rep, digest=hashlib.sha256(body.encode()).hexdigest(),
        created_by=u["id"], created_at=now()))
    return token


def stored_snapshot(db, key, token):
    from migrations.runtime_v7 import report_snapshots

    row = db.execute(select(report_snapshots).where(report_snapshots.c.token == token)).mappings().first()
    if row is None or row["kind"] != key:
        fail(404, "That report preview is no longer available. Run the report again")
    data = row["data"] if isinstance(row["data"], dict) else json.loads(row["data"])
    if hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest() != row["digest"]:
        fail(409, "The stored report preview failed its integrity check")
    return data


# ---------- exports: CSV, Excel and PDF ----------


def csv_bytes(rep) -> str:
    buf = io.StringIO(newline="")
    w = csv.writer(buf)
    w.writerow([rep["title"]])
    w.writerow([f"AED · Asia/Dubai · {rep['period'].get('start')} to {rep['period'].get('end')}"])
    for c in rep["summary"]:
        w.writerow([safe_cell(c["label"]), safe_cell(c["value"])])
    for sec in rep["sections"]:
        w.writerow([])
        w.writerow([safe_cell(sec["title"])])
        w.writerow([safe_cell(h) for h in sec["header"]])
        for r in sec["rows"]:
            w.writerow([safe_cell(c) for c in r])
    return "﻿" + buf.getvalue()


def col_letter(i):
    out_ = ""
    i += 1
    while i:
        i, rem = divmod(i - 1, 26)
        out_ = chr(65 + rem) + out_
    return out_


def xlsx_bytes(rep) -> bytes:
    """Minimal standards-compliant workbook: one sheet per section, numeric cells for amounts."""
    sheets = [dict(name="Summary", header=["Measure", "Value"], rows=[[c["label"], c["value"]] for c in rep["summary"]], numeric=[1])] if rep["summary"] else []
    sheets += [dict(name=sec["title"], header=sec["header"], rows=sec["rows"], numeric=sec["numeric"]) for sec in rep["sections"]]
    seen = set()
    names = []
    for sh in sheets:
        base = re.sub(r"[\[\]:*?/\\]", " ", sh["name"])[:28] or "Sheet"
        n, cand = 1, base
        while cand.lower() in seen:
            n += 1
            cand = f"{base[:25]} {n}"
        seen.add(cand.lower())
        names.append(cand)

    def cell(ref, value, numeric, style=0):
        # Excel stores IEEE doubles (15 significant digits); larger amounts stay exact as text.
        if numeric and isinstance(value, str) and DECIMAL.fullmatch(value) and len(value.lstrip("-").replace(".", "").lstrip("0")) <= 15:
            return f'<c r="{ref}" s="2"><v>{value}</v></c>'
        text_ = escape(str(safe_cell(value)) if value is not None else "")
        return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{text_}</t></is></c>'

    parts = {}
    for idx, sh in enumerate(sheets, 1):
        rows_xml = [f'<row r="1">{"".join(cell(col_letter(i) + "1", h, False, 1) for i, h in enumerate(sh["header"]))}</row>']
        for r_i, r in enumerate(sh["rows"], 2):
            rows_xml.append(f'<row r="{r_i}">{"".join(cell(col_letter(i) + str(r_i), v, i in sh["numeric"]) for i, v in enumerate(r))}</row>')
        widths = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{min(48, max(12, max([len(str(h))] + [len(str(r[i])) for r in sh["rows"] if i < len(r)]) + 2))}" customWidth="1"/>' for i, h in enumerate(sh["header"]))
        parts[f"xl/worksheets/sheet{idx}.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{widths}</cols><sheetData>{"".join(rows_xml)}</sheetData></worksheet>'
        )
    sheet_tags = "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
    rels = "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
    rels += f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    types = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' + types + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{sheet_tags}</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>')
        for name, xml in parts.items():
            z.writestr(name, xml)
    return buf.getvalue()


@router.get("/export/{key}")
def export(key: str, format: str = Query(pattern="^(csv|xlsx|pdf)$"), start: date | None = None, end: date | None = None, as_of: date | None = None,
           account_id: int | None = None, project_id: int | None = None, q_: str | None = Query(None, alias="q", max_length=120),
           snapshot: str | None = Query(None, pattern="^[0-9a-f]{32}$"), ctx=Depends(reader)):
    """Export the previewed report exactly as shown (``snapshot`` from the preview); without one the
    report is run now. The database transaction is released before any PDF rendering."""
    db, u = ctx
    rep = stored_snapshot(db, key, snapshot) if snapshot else run(key, start, end, as_of, account_id, project_id, q_, ctx, snapshot=False)
    stem = f"masara-{key}-{rep['period'].get('end') or today().isoformat()}"
    record(db, f"reports.export.{key}.{format}", u["id"], detail=f"snapshot {snapshot}" if snapshot else "")
    if format == "csv":
        return Response(csv_bytes(rep), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={stem}.csv"})
    if format == "xlsx":
        return Response(xlsx_bytes(rep), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename={stem}.xlsx"})
    html = docrender.render_report_html(rep, B.company_block(B.profile(db)))
    db.commit()  # release the read snapshot before waiting on the renderer
    return Response(docrender.render_pdf(html), media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename={stem}.pdf", "X-Content-Type-Options": "nosniff"})


# ---------- unified timeline ----------


def timeline_items(db, client_id=None, project_id=None, lead_id=None):
    names = dict(db.execute(select(users.c.id, users.c.name)).all())
    items = []

    def add(at, source, kind, summary, actor=None, ref=None):
        items.append(dict(at=at.isoformat() + ("Z" if isinstance(at, datetime) else ""), source=source, kind=kind, summary=summary, actor=names.get(actor, ""), ref=ref))

    lead_ids = []
    project_ids = []
    cp_ids = []
    if client_id:
        lead_ids = list(db.scalars(select(leads.c.id).where(leads.c.client_id == client_id)))
        project_ids = list(db.scalars(select(projects.c.id).where(projects.c.client_id == client_id)))
        cp_ids = list(db.scalars(select(counterparties.c.id).where(counterparties.c.client_id == client_id)))
    if lead_id:
        lead_ids.append(lead_id)
    if project_id:
        project_ids.append(project_id)
    crm_cond = []
    if client_id:
        crm_cond.append(crm_events.c.client_id == client_id)
    if lead_ids:
        crm_cond.append(crm_events.c.lead_id.in_(lead_ids))
    if crm_cond:
        for r in db.execute(select(crm_events).where(or_(*crm_cond)).order_by(crm_events.c.at.desc()).limit(200)).mappings():
            add(r["at"], "crm", r["kind"], r["summary"], r["actor"], dict(type="lead", id=r["lead_id"]) if r["lead_id"] else dict(type="client", id=r["client_id"]))
    mcond = []
    if client_id:
        mcond.append(meetings.c.client_id == client_id)
    if lead_ids:
        mcond.append(meetings.c.lead_id.in_(lead_ids))
    if project_ids:
        mcond.append(meetings.c.project_id.in_(project_ids))
    if mcond:
        for r in db.execute(select(meetings).where(or_(*mcond)).order_by(meetings.c.at.desc()).limit(100)).mappings():
            add(r["at"], "meeting", "meeting", (r["summary"] or "Meeting")[:300], r["owner_id"], dict(type="meeting", id=r["id"]))
    if project_ids:
        for r in db.execute(select(project_events).where(project_events.c.project_id.in_(project_ids)).order_by(project_events.c.at.desc()).limit(200)).mappings():
            add(r["at"], "project", r["kind"], r["summary"], r["actor"], dict(type="project", id=r["project_id"]))
    dcond = []
    if client_id:
        dcond.append(documents.c.client_id == client_id)
    if project_ids:
        dcond.append(documents.c.project_id.in_(project_ids))
    if lead_ids:
        dcond.append(documents.c.lead_id.in_(lead_ids))
    if dcond:
        for r in db.execute(
            select(document_events, documents.c.number, documents.c.kind.label("dkind")).join(documents, documents.c.id == document_events.c.document_id)
            .where(or_(*dcond)).order_by(document_events.c.at.desc()).limit(300)
        ).mappings():
            add(r["at"], "document", r["kind"], f"{(r['number'] or 'Draft')}: {r['summary']}", r["actor"], dict(type=r["dkind"], id=r["document_id"]))
    fcond = []
    if cp_ids:
        fcond.append(events.c.counterparty_id.in_(cp_ids))
    if project_ids:
        fcond.append(events.c.project_id.in_(project_ids))
    if fcond:
        for r in db.execute(select(events).where(or_(*fcond)).order_by(events.c.posted_at.desc()).limit(200)).mappings():
            add(r["posted_at"], "finance", r["kind"], f"{r['number']} · {r['description']} · AED {s(r['amount'])}", r["prepared_by"], dict(type="finance", id=r["id"]))
    items.sort(key=lambda x: x["at"], reverse=True)
    return items


@router.get("/timeline")
def timeline(client_id: int | None = None, project_id: int | None = None, lead_id: int | None = None, source: str | None = Query(None, pattern="^(crm|meeting|project|document|finance)$"),
             limit: int = Query(60, ge=1, le=300), ctx=Depends(reader)):
    db, u = ctx
    if not (client_id or project_id or lead_id):
        fail(422, "Choose a client, project or lead")
    items = timeline_items(db, client_id, project_id, lead_id)
    if source:
        items = [i for i in items if i["source"] == source]
    return {"items": items[:limit], "total": len(items)}


# ---------- dashboards, notifications and global search ----------


def home_billing(db, u):
    """Company billing figures for the overview dashboard. Every figure is a count or sum over MySQL records."""
    t = today()
    month = t.replace(day=1)
    open_rows = [r for r in invoice_rows(db, t) if r["state"]["balance"] > 0]
    overdue = [r for r in open_rows if r["late"] > 0]
    quotes = [dict(m) for m in db.execute(select(documents).where(documents.c.kind == "quotation", documents.c.status == "issued")).mappings()]
    cl = B.party_names(db)
    accepted_unbilled = []
    for d in (dict(m) for m in db.execute(select(documents).where(documents.c.kind == "quotation", documents.c.status == "accepted")).mappings()):
        plan = B.billing_plan(db, d)
        if Decimal(plan["remaining"]) > 0:
            accepted_unbilled.append(dict(id=d["id"], number=d["number"], client=cl.get(d["client_id"], ""), remaining=plan["remaining"]))
    mine = db.execute(select(documents.c.id, documents.c.title, documents.c.kind, documents.c.updated_at).where(documents.c.created_by == u["id"], documents.c.status == "draft", documents.c.kind.in_(("quotation", "invoice"))).order_by(documents.c.updated_at.desc()).limit(5)).mappings()
    return dict(
        invoiced_month=s(issued_invoices_between(db, month, t)),
        received_month=s(receipts_between(db, month, t)),
        outstanding=s(sum((r["state"]["balance"] for r in open_rows), ZERO)),
        overdue=s(sum((r["state"]["balance"] for r in overdue), ZERO)),
        overdue_count=len(overdue),
        open_invoices=len(open_rows),
        quotes_open=len(quotes),
        quotes_open_value=s(sum((q(d["total"]) for d in quotes), ZERO)),
        quotes_expiring=sum(1 for d in quotes if d["due_date"] and 0 <= (d["due_date"] - t).days <= 3),
        accepted_unbilled=accepted_unbilled[:5],
        accepted_unbilled_count=len(accepted_unbilled),
        my_drafts=[out(m) for m in mine],
        top_overdue=[dict(id=r["doc"]["id"], number=r["doc"]["number"], client=cl.get(r["doc"]["client_id"], ""), balance=s(r["state"]["balance"]), days=r["late"]) for r in sorted(overdue, key=lambda x: -x["late"])[:5]],
    )


@router.get("/home")
def home(ctx=Depends(reader)):
    db, u = ctx
    return jsonable_encoder(home_billing(db, u))


@router.get("/notifications")
def notifications(ctx=Depends(reader)):
    """Billing notices for the bell: overdue invoices, expiring or unanswered quotations, unbilled acceptances, unapplied credits."""
    db, u = ctx
    h = home_billing(db, u)
    items = []
    if h["overdue_count"]:
        items.append(dict(kind="overdue-invoices", severity="warn", title=f"{h['overdue_count']} overdue invoice{'s' if h['overdue_count'] != 1 else ''}", detail=f"AED {h['overdue']} past due", href="/admin/invoices?state=overdue"))
    if h["quotes_expiring"]:
        items.append(dict(kind="quotes-expiring", severity="info", title=f"{h['quotes_expiring']} quotation{'s' if h['quotes_expiring'] != 1 else ''} expiring within 3 days", detail="Follow up with the client", href="/admin/quotations?status=issued"))
    expired = db.scalar(select(func.count()).select_from(documents).where(documents.c.kind == "quotation", documents.c.status == "issued", documents.c.due_date < today()))
    if expired:
        items.append(dict(kind="quotes-expired", severity="info", title=f"{expired} quotation{'s' if expired != 1 else ''} past validity", detail="Revise, accept or decline", href="/admin/quotations?status=expired"))
    if h["accepted_unbilled_count"]:
        items.append(dict(kind="accepted-unbilled", severity="info", title=f"{h['accepted_unbilled_count']} accepted quotation{'s' if h['accepted_unbilled_count'] != 1 else ''} not fully invoiced", detail="Bill an advance, milestone or final invoice", href="/admin/quotations?status=accepted"))
    if u["canWriteFinance"]:
        credits = Decimal(L.aging(db, "receivable", today())["unapplied_total"])
        if credits > 0:
            items.append(dict(kind="customer-credit", severity="info", title="Unapplied customer credit", detail=f"AED {s(credits)} to apply or refund", href="/admin/invoices?kind=credit_note"))
    return {"items": items}


def like(col, text_):
    return col.contains(text_, autoescape=True)


@router.get("/search")
def search(q_: str = Query(alias="q", min_length=1, max_length=120), ctx=Depends(reader)):
    """One search across completed modules. Returns links, never record bodies."""
    db, u = ctx
    t = q_.strip()
    res = []

    def add(kind, id_, label, sub, href):
        res.append(dict(kind=kind, id=id_, label=label, sub=sub, href=href))

    for r in db.execute(select(leads.c.id, leads.c.name, leads.c.stage).where(leads.c.archived == False, or_(like(leads.c.name, t), like(leads.c.contact, t), like(leads.c.email, t))).order_by(leads.c.id.desc()).limit(6)):
        add("lead", r.id, r.name, "Lead · " + r.stage, f"/admin/crm?lead={r.id}")
    for r in db.execute(select(clients.c.id, clients.c.name).where(or_(like(clients.c.name, t), like(clients.c.email, t))).order_by(clients.c.id.desc()).limit(6)):
        add("client", r.id, r.name, "Client", f"/admin/crm?client={r.id}")
    for r in db.execute(select(projects.c.id, projects.c.name, projects.c.status).where(projects.c.archived == False, like(projects.c.name, t)).order_by(projects.c.id.desc()).limit(6)):
        add("project", r.id, r.name, "Project · " + r.status, f"/admin/projects?project={r.id}")
    for r in db.execute(select(tasks.c.id, tasks.c.title, tasks.c.project_id, tasks.c.status).where(tasks.c.archived == False, like(tasks.c.title, t)).order_by(tasks.c.id.desc()).limit(5)):
        add("task", r.id, r.title, "Task · " + r.status, f"/admin/projects?project={r.project_id}&task={r.id}")
    cl = B.party_names(db)
    for d in db.execute(select(documents).where(documents.c.status != "void", or_(like(documents.c.number, t), like(documents.c.title, t), like(documents.c.reference, t))).order_by(documents.c.id.desc()).limit(8)).mappings():
        kind = d["kind"]
        page = "quotations" if kind == "quotation" else "invoices"
        add(kind, d["id"], d["number"] or f"Draft {kind.replace('_', ' ')}", f"{kind.replace('_', ' ').title()} · {cl.get(d['client_id'], '')} · AED {s(d['total'])}", f"/admin/{page}?doc={d['id']}")
    named = db.execute(select(documents).where(documents.c.kind != "receipt", documents.c.status != "void", documents.c.client_id.in_(select(clients.c.id).where(like(clients.c.name, t)))).order_by(documents.c.id.desc()).limit(4)).mappings()
    for d in named:
        if not any(r["kind"] == d["kind"] and r["id"] == d["id"] for r in res):
            page = "quotations" if d["kind"] == "quotation" else "invoices"
            add(d["kind"], d["id"], d["number"] or "Draft", f"{d['kind'].replace('_', ' ').title()} · {cl.get(d['client_id'], '')}", f"/admin/{page}?doc={d['id']}")
    for r in db.execute(select(events.c.id, events.c.number, events.c.description, events.c.amount).where(or_(like(events.c.number, t), like(events.c.description, t), like(events.c.reference, t))).order_by(events.c.id.desc()).limit(5)):
        add("transaction", r.id, r.number, f"{r.description[:70]} · AED {s(r.amount)}", f"/admin/accounts?event={r.id}")
    for r in db.execute(select(subscriptions.c.id, subscriptions.c.name, subscriptions.c.renewal_date).where(like(subscriptions.c.name, t)).limit(4)):
        add("subscription", r.id, r.name, f"Renews {r.renewal_date}", "/admin/subscriptions")
    for r in db.execute(select(expense_requests.c.id, expense_requests.c.title, expense_requests.c.status).where(like(expense_requests.c.title, t), or_(expense_requests.c.status != "draft", expense_requests.c.claimant_id == u["id"])).limit(4)):
        add("expense", r.id, r.title, "Expense request · " + r.status, "/admin/accounts?view=requests")
    record(db, "reports.search", u["id"])
    return {"items": res[:40]}
