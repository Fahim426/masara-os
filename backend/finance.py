"""Phase 4 finance API: accounting, expenses, banking, subscriptions and renewals.

All four founders read company finances and may submit their own expense
requests. Only the active finance-seat holder may post, approve, allocate,
reconcile, reverse, close periods or change finance configuration. The seat is
re-checked inside the write transaction after taking the finance lock.
"""

import hashlib
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote, unquote
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from migrations.runtime_v6 import (
    accounts,
    categories,
    clients,
    counterparties,
    entries,
    events,
    expense_requests,
    finance_files,
    finance_lock,
    lines,
    match_members,
    matches,
    periods,
    prepaid,
    projects,
    renewal_reminders,
    request_events,
    settlements,
    statements,
    subscriptions,
    bank_lines,
)
from .config import PREFIX, engine
from .crm import command, csv_response, fail, insert, now, out, rows, today
from .schema import seat, users
from .security import COOKIE, identity, record
from . import finance_models as fm
from . import ledger as L
from .ledger import ZERO, Line, q, s

router = APIRouter(prefix=PREFIX + "/finance")
REQUEST_OPEN = ("draft", "returned")


# ---------- access ----------


def reader(request: Request):
    with Session(engine.execution_options(isolation_level="REPEATABLE READ")) as db:
        u = identity(db, request)
        if not u["canReadFinance"]:
            record(db, "finance.read.denied", u["id"])
            db.commit()
            fail(403, "Founder access required")
        yield db, u
        db.commit()


def write(request: Request, payload, fn, seat_required=True, keyed=True, fresh=False):
    """One serialized transaction: identity, finance lock, seat check, idempotency, work.

    ``fresh`` marks sensitive commands (bank details, closes, reversals, voids, manual journals)
    that need a sign-in or reauthentication within the last 15 minutes. In production the seat
    holder must also have two-factor authentication enabled."""
    for attempt in range(3):
        with Session(engine.execution_options(isolation_level="READ COMMITTED")) as db:
            try:
                db.scalar(select(finance_lock.c.id).where(finance_lock.c.id == 1).with_for_update())
                u = identity(db, request, True, fresh=fresh)
                if not u["founder"]:
                    record(db, "finance.write.denied", u["id"])
                    db.commit()
                    fail(403, "Founder access required")
                # The posting, close and allocation routines accept an actor only with that founder's
                # own live session on this connection (matched by digest; cleared before commit and
                # whenever the connection returns to the pool).
                db.execute(text("SET @masara_session = :raw"), {"raw": request.cookies.get(COOKIE, "")})
                if seat_required and not u["canWriteFinance"]:
                    record(db, "finance.write.denied", u["id"])
                    db.commit()
                    fail(403, "Only the designated finance founder can do this")
                if seat_required and u["mfaRequired"] and not u["mfaEnabled"]:
                    fail(403, "Enable two-factor authentication in Settings before recording financial transactions")
                work = lambda: jsonable_encoder(fn(db, u))
                result = command(request, db, u, jsonable_encoder(payload), work) if keyed else work()
                db.execute(text("SET @masara_session = NULL"))
                db.commit()
                return result
            except DBAPIError as err:
                db.rollback()
                if getattr(err.orig, "args", [None])[0] in (1205, 1213) and attempt < 2:
                    continue
                L.gateway_error(err)


def audit(db, u, action, target="", detail=""):
    record(db, "finance." + action, u["id"], target, detail)


def names(db):
    return dict(db.execute(select(users.c.id, users.c.name)).all())


# ---------- reference data ----------


@router.get("/accounts")
def list_accounts(as_of: date | None = None, ctx=Depends(reader)):
    db, u = ctx
    data = L.account_balances(db, as_of or today())
    return [out(a) for a in data]


@router.post("/accounts", status_code=201)
def create_account(b: fm.AccountIn, request: Request):
    def run(db, u):
        if db.scalar(select(accounts.c.id).where(accounts.c.code == b.code)):
            fail(409, "That account code is already used")
        if b.control in L.CASH_CONTROLS and b.kind != "asset":
            fail(422, "Cash and bank accounts are assets")
        i = insert(db, accounts, **b.model_dump(), active=True, postable=True, system=False, created_at=now(), version=1)
        audit(db, u, "account.created")
        return {"id": i}

    return write(request, b, run)


@router.patch("/accounts/{i:int}")
def edit_account(i: int, b: fm.AccountEdit, request: Request):
    def run(db, u):
        a = L.account(db, i)
        if a["version"] != b.version:
            fail(409, "This account changed. Refresh before saving.")
        values = b.model_dump(exclude_unset=True, exclude={"version"})
        posted = db.scalar(select(lines.c.id).where(lines.c.account_id == i).limit(1))
        if posted and ({"term", "cash_flow"} & set(values)):
            fail(409, "Classification is frozen after the first posting")
        if a["system"] and values.get("active") is False:
            fail(409, "System control accounts cannot be deactivated")
        if a["code"] in ("1150", "2100") and values.get("active"):
            fail(409, "VAT accounts stay inactive until an approved VAT policy exists")
        db.execute(accounts.update().where(accounts.c.id == i).values(**values, version=a["version"] + 1))
        audit(db, u, "account.updated")
        return {"id": i}

    return write(request, b, run, keyed=False)


@router.get("/categories")
def list_categories(ctx=Depends(reader)):
    db, u = ctx
    return rows(
        db,
        select(categories, accounts.c.code.label("account_code"), accounts.c.name.label("account_name"))
        .join(accounts, accounts.c.id == categories.c.account_id)
        .order_by(categories.c.misc, categories.c.name),
    )


def expense_account(db, i):
    a = L.account(db, i)
    if a["kind"] != "expense" or not a["active"]:
        fail(422, "Map categories to an active expense account")


@router.post("/categories", status_code=201)
def create_category(b: fm.CategoryIn, request: Request):
    def run(db, u):
        expense_account(db, b.account_id)
        if db.scalar(select(categories.c.id).where(categories.c.code == b.code)):
            fail(409, "That category code is already used")
        i = insert(db, categories, **b.model_dump(), active=True, version=1)
        audit(db, u, "category.created")
        return {"id": i}

    return write(request, b, run)


@router.patch("/categories/{i:int}")
def edit_category(i: int, b: fm.CategoryEdit, request: Request):
    def run(db, u):
        c = L.category(db, i)
        if c["version"] != b.version:
            fail(409, "This category changed. Refresh before saving.")
        values = b.model_dump(exclude_unset=True, exclude={"version"})
        if values.get("account_id"):
            expense_account(db, values["account_id"])
        db.execute(categories.update().where(categories.c.id == i).values(**values, version=c["version"] + 1))
        audit(db, u, "category.updated")
        return {"id": i}

    return write(request, b, run, keyed=False)


@router.get("/counterparties")
def list_counterparties(kind: str | None = None, q_: str | None = Query(None, alias="q"), ctx=Depends(reader)):
    db, u = ctx
    stmt = select(counterparties).order_by(counterparties.c.name).limit(200)
    if kind:
        stmt = stmt.where(counterparties.c.kind == kind)
    if q_:
        stmt = stmt.where(counterparties.c.name.contains(q_, autoescape=True))
    return rows(db, stmt)


@router.post("/counterparties", status_code=201)
def create_counterparty(b: fm.CounterpartyIn, request: Request):
    def run(db, u):
        if b.client_id:
            return {"id": L.customer_for_client(db, b.client_id)}
        if db.scalar(select(counterparties.c.id).where(counterparties.c.kind == b.kind, counterparties.c.name == b.name)):
            fail(409, f"A {b.kind} with this name exists")
        i = insert(db, counterparties, kind=b.kind, name=b.name, email=b.email, notes=b.notes, created_at=now())
        audit(db, u, "counterparty.created")
        return {"id": i}

    return write(request, b, run)


@router.get("/periods")
def list_periods(ctx=Depends(reader)):
    db, u = ctx
    who = names(db)
    found = rows(db, select(periods).order_by(periods.c.start_date.desc()))
    for p in found:
        p["closed_by_name"] = who.get(p["closed_by"], "")
        p["entries"] = db.scalar(select(func.count()).select_from(entries).where(entries.c.period_id == p["id"]))
    return found


# ---------- transactions ----------


@router.post("/transactions/income", status_code=201)
def record_income(b: fm.IncomeIn, request: Request):
    def run(db, u):
        party = L.resolve_customer(db, b.client_id, b.counterparty_id)
        cp = party["id"] if party else None
        L.project_ok(db, b.project_id)
        income = L.account(db, b.account_id) if b.account_id else L.by_code(db, "4000")
        if income["kind"] != "income":
            fail(422, "Choose an income account")
        if b.treatment == "received":
            cash = L.cash_account(db, b.cash_account_id or 0)
            debit = Line(cash["id"], debit=b.amount, counterparty_id=cp, memo=b.description)
            credit = Line(income["id"], credit=b.amount, counterparty_id=cp, project_id=b.project_id, memo=b.description)
            base = f"income|acct{cash['id']}|{b.reference}" if b.reference else None
        elif b.treatment == "receivable":
            if not cp:
                fail(422, "Choose the customer who owes this amount")
            ar = L.control_account(db, "receivable")
            due = b.due_date or b.date
            if due < b.date:
                fail(422, "The due date cannot be before the transaction date")
            debit = Line(ar["id"], debit=b.amount, counterparty_id=cp, project_id=b.project_id, due_date=due, memo=b.description)
            credit = Line(income["id"], credit=b.amount, counterparty_id=cp, project_id=b.project_id, memo=b.description)
            base = f"income|{cp}|{b.reference}" if b.reference else None
        else:
            if not cp:
                fail(422, "Choose the customer who paid in advance")
            cash = L.cash_account(db, b.cash_account_id or 0)
            adv = L.control_account(db, "advance")
            debit = Line(cash["id"], debit=b.amount, counterparty_id=cp, memo=b.description)
            credit = Line(adv["id"], credit=b.amount, counterparty_id=cp, project_id=b.project_id, memo=b.description)
            base = f"income|acct{cash['id']}|{b.reference}" if b.reference else None
        ev = L.post(
            db, u, "income", b.date, [debit, credit],
            description=b.description, reference=b.reference, dedupe_base=base,
            counterparty_id=cp, project_id=b.project_id,
            cash_account_id=b.cash_account_id if b.treatment != "receivable" else None,
            treatment=b.treatment, due_date=b.due_date, payload=jsonable_encoder(b), bank_reference=b.reference,
        )
        audit(db, u, "income.posted")
        return ev

    return write(request, b, run)


def post_expense(db, u, *, d, amount, cat_id, description, reference, project_id, treatment,
                 cash_account_id, due_date, counterparty_id, prepaid_months, prepaid_start,
                 evidence, request_id=None, subscription_id=None, payload=None, base=None):
    cat = L.category(db, cat_id)
    if not cat["active"]:
        fail(422, "This expense category is inactive")
    if cat["misc"] and (len(description.strip()) < 10 or not evidence):
        fail(422, "Miscellaneous expenses need a clear description (10+ characters) and a receipt or documented exception")
    L.project_ok(db, project_id)
    debit_account = cat["account_id"]
    if prepaid_months:
        start = (prepaid_start or d).replace(day=1)
        if start < d.replace(day=1):
            fail(422, "A prepaid schedule starts in or after the month of payment")
        debit_account = L.control_account(db, "prepaid")["id"]
    rows_ = [Line(debit_account, debit=amount, project_id=project_id, category_id=cat["id"], counterparty_id=None, memo=description)]
    if treatment == "paid":
        cash = L.cash_account(db, cash_account_id or 0)
        rows_.append(Line(cash["id"], credit=amount, counterparty_id=counterparty_id, memo=description))
        base = base or (f"expense|{counterparty_id or 'acct' + str(cash['id'])}|{reference}" if reference else None)
    else:
        if not counterparty_id:
            fail(422, "Choose the supplier or claimant who is owed this amount")
        due = due_date or d
        if due < d:
            fail(422, "The due date cannot be before the transaction date")
        ap = L.control_account(db, "payable")
        rows_.append(Line(ap["id"], credit=amount, counterparty_id=counterparty_id, project_id=project_id, due_date=due, memo=description))
        base = base or (f"expense|{counterparty_id}|{reference}" if reference else None)
    ev = L.post(
        db, u, "expense", d, rows_,
        description=description, reference=reference, dedupe_base=base,
        counterparty_id=counterparty_id, project_id=project_id,
        cash_account_id=cash_account_id if treatment == "paid" else None,
        category_id=cat["id"], treatment="prepaid" if prepaid_months else treatment,
        due_date=due_date, request_id=request_id, subscription_id=subscription_id, payload=payload,
    )
    if prepaid_months:
        insert(
            db, prepaid, event_id=ev["id"], category_id=cat["id"], account_id=cat["account_id"],
            project_id=project_id, total=q(amount), start_month=start, months=prepaid_months,
        )
    return ev


@router.post("/transactions/expense", status_code=201)
def record_expense(b: fm.ExpenseIn, request: Request):
    def run(db, u):
        cp = None
        if b.counterparty_id:
            cp = L.counterparty(db, b.counterparty_id, "supplier", "claimant")["id"]
        elif b.supplier:
            cp = L.supplier_named(db, b.supplier)
        ev = post_expense(
            db, u, d=b.date, amount=b.amount, cat_id=b.category_id, description=b.description,
            reference=b.reference, project_id=b.project_id, treatment=b.treatment,
            cash_account_id=b.cash_account_id, due_date=b.due_date, counterparty_id=cp,
            prepaid_months=b.prepaid_months, prepaid_start=b.prepaid_start,
            evidence=bool(b.reference or b.evidence_note), payload=jsonable_encoder(b),
        )
        audit(db, u, "expense.posted")
        return ev

    return write(request, b, run)


def settlement_payment(db, u, b, kind):
    cash = L.cash_account(db, b.cash_account_id)
    if kind == "receipt":
        cp = L.counterparty(db, b.counterparty_id, "customer")
        ctrl = L.control_account(db, "receivable")
        rows_ = [
            Line(cash["id"], debit=b.amount, counterparty_id=cp["id"], memo=b.description),
            Line(ctrl["id"], credit=b.amount, counterparty_id=cp["id"], memo=b.description),
        ]
    else:
        cp = L.counterparty(db, b.counterparty_id, "supplier", "claimant")
        ctrl = L.control_account(db, "payable")
        rows_ = [
            Line(ctrl["id"], debit=b.amount, counterparty_id=cp["id"], memo=b.description),
            Line(cash["id"], credit=b.amount, counterparty_id=cp["id"], memo=b.description),
        ]
    allocated = sum((a.amount for a in b.allocations), Decimal(0))
    if allocated > b.amount:
        fail(422, "Allocations exceed the amount received or paid")
    ev = L.post(
        db, u, kind, b.date, rows_,
        description=b.description or ("Customer receipt" if kind == "receipt" else "Supplier payment") + " · " + cp["name"],
        reference=b.reference, dedupe_base=f"{kind}|acct{cash['id']}|{b.reference}",
        counterparty_id=cp["id"], cash_account_id=cash["id"], payload=jsonable_encoder(b),
    )
    own = next(l for l in L.entry_lines(db, ev["id"]) if l["account_id"] == ctrl["id"])
    remaining = []
    for a in b.allocations:
        item = L.line_with_entry(db, a.line_id)
        if item["account_id"] != ctrl["id"] or item["counterparty_id"] != cp["id"]:
            fail(422, "Allocate only to this counterparty's open items")
        if kind == "receipt":
            L.settle(db, u, a.line_id, own["id"], a.amount, b.date, ev["id"])
        else:
            L.settle(db, u, own["id"], a.line_id, a.amount, b.date, ev["id"])
        remaining.append({"line_id": a.line_id, "remaining": s(L.residual(db, a.line_id))})
    ev["allocations"] = remaining
    ev["unallocated"] = s(b.amount - allocated)
    return ev


@router.post("/transactions/receipt", status_code=201)
def record_receipt(b: fm.SettlementIn, request: Request):
    def run(db, u):
        ev = settlement_payment(db, u, b, "receipt")
        audit(db, u, "receipt.posted")
        return ev

    return write(request, b, run)


@router.post("/transactions/payment", status_code=201)
def record_payment(b: fm.SettlementIn, request: Request):
    def run(db, u):
        ev = settlement_payment(db, u, b, "payment")
        audit(db, u, "payment.posted")
        return ev

    return write(request, b, run)


@router.post("/transactions/transfer", status_code=201)
def record_transfer(b: fm.TransferIn, request: Request):
    def run(db, u):
        src, dst = L.cash_account(db, b.from_account_id), L.cash_account(db, b.to_account_id)
        if src["id"] == dst["id"]:
            fail(422, "Choose two different accounts")
        ev = L.post(
            db, u, "transfer", b.date,
            [Line(dst["id"], debit=b.amount, memo=b.description), Line(src["id"], credit=b.amount, memo=b.description)],
            description=b.description or f"Transfer {src['name']} → {dst['name']}",
            reference=b.reference, dedupe_base=f"transfer|acct{src['id']}|{b.reference}" if b.reference else None,
            cash_account_id=src["id"], payload=jsonable_encoder(b),
        )
        audit(db, u, "transfer.posted")
        return ev

    return write(request, b, run)


def journal(db, u, b, kind):
    rows_ = []
    for l in b.lines:
        a = L.account(db, l.account_id)
        if kind == "journal" and a["control"] in L.PROTECTED_CONTROLS:
            fail(422, f"{a['code']} {a['name']} needs its own transaction type (income, expense, receipt, payment or opening balance), not a manual journal")
        rows_.append(
            Line(
                a["id"],
                debit=l.amount if l.side == "debit" else 0,
                credit=l.amount if l.side == "credit" else 0,
                counterparty_id=l.counterparty_id,
                project_id=l.project_id,
                due_date=l.due_date,
                memo=l.memo or b.description,
            )
        )
    return L.post(
        db, u, kind, b.date, rows_, description=b.description, reference=b.reference,
        dedupe_base=f"{kind}|{b.reference}" if b.reference else None, payload=jsonable_encoder(b),
    )


@router.post("/transactions/journal", status_code=201)
def record_journal(b: fm.JournalIn, request: Request):
    def run(db, u):
        ev = journal(db, u, b, "journal")
        audit(db, u, "journal.posted")
        return ev

    return write(request, b, run, fresh=True)


@router.get("/opening-review")
def opening_review(ctx=Depends(reader)):
    from migrations.release_0012 import OPENING_STATE
    from .readiness import state

    db, _ = ctx
    opening = db.execute(text(OPENING_STATE)).one()
    return {"profile_version": db.scalar(text("SELECT version FROM company_profile WHERE id=1")),
            "last_opening_change": opening.last_change, "zero_opening": opening.live == 0,
            "approved": bool(state(db).get("openings_ok"))}


@router.post("/opening-review", status_code=201)
def approve_openings(b: fm.OpeningReviewIn, request: Request):
    """Attest the checked ledger (including an explicitly verified zero opening) and policy."""
    from migrations.release_0012 import OPENING_STATE
    from .readiness import state

    def run(db, u):
        status = state(db)
        opening = db.execute(text(OPENING_STATE)).one()
        version = db.scalar(text("SELECT version FROM company_profile WHERE id=1"))
        if not status.get("statutory_ok") or not status.get("advances_ok"):
            fail(409, "Complete the statutory profile and resolve historical advance exceptions before approval")
        if (b.profile_version != version or b.last_opening_change != opening.last_change or opening.late
                or b.zero_opening != (opening.live == 0) or not b.evidence.strip()):
            fail(409, "The opening review must match the current profile and posted opening balances")
        db.execute(text("""INSERT INTO opening_reviews(profile_version,last_change,zero_opening,evidence,actor,tax_treatment)
                           VALUES(:version,:last,:zero,:evidence,:actor,'no_vat_charged')"""),
                   dict(version=version, last=opening.last_change, zero=b.zero_opening, evidence=b.evidence.strip(), actor=u["id"]))
        audit(db, u, "opening.approved", f"profile:{version}", b.evidence.strip())
        return {"approved": True, "last_opening_change": opening.last_change}

    return write(request, b, run, fresh=True)


@router.post("/transactions/opening", status_code=201)
def record_opening(b: fm.JournalIn, request: Request):
    def run(db, u):
        for l in b.lines:
            a = L.account(db, l.account_id)
            if a["kind"] in ("income", "expense"):
                fail(422, "Opening balances use balance-sheet accounts only")
        ev = journal(db, u, b, "opening")
        audit(db, u, "opening.posted")
        return ev

    return write(request, b, run, fresh=True)


@router.post("/transactions/advance-recognition", status_code=201)
def recognize_advance(b: fm.AdvanceRecognitionIn, request: Request):
    def run(db, u):
        from .billing import reserved_advance_events

        cp = L.counterparty(db, b.counterparty_id, "customer")
        sources = L.advance_sources(db, cp["id"], b.date, exclude_events=reserved_advance_events(db))
        available = sum((c for _, c in sources), ZERO)
        if b.amount > available:
            fail(409, f"Only AED {s(available)} of this customer's advance was held and unapplied on {b.date.isoformat()}. "
                      "Advances invoiced against a quotation are earned through that quotation's invoices.")
        income = L.account(db, b.account_id) if b.account_id else L.by_code(db, "4000")
        if income["kind"] != "income":
            fail(422, "Choose an income account")
        adv = L.control_account(db, "advance")
        ev = L.post(
            db, u, "recognition", b.date,
            [
                Line(adv["id"], debit=b.amount, counterparty_id=cp["id"], project_id=b.project_id, memo="Advance earned"),
                Line(income["id"], credit=b.amount, counterparty_id=cp["id"], project_id=b.project_id, memo="Advance earned"),
            ],
            description=b.description or f"Recognize advance · {cp['name']}",
            counterparty_id=cp["id"], project_id=b.project_id, payload=jsonable_encoder(b),
        )
        L.consume_advance(db, u, ev["id"], sources, b.date)
        audit(db, u, "advance.recognized")
        return ev

    return write(request, b, run)


@router.post("/events/{i:int}/reverse", status_code=201)
def reverse_event(i: int, b: fm.ReverseIn, request: Request):
    def run(db, u):
        from migrations.runtime_v7 import documents as billing_docs, payments as billing_payments

        if db.scalar(select(billing_docs.c.id).where(billing_docs.c.event_id == i)) or db.scalar(
            select(billing_payments.c.id).where(billing_payments.c.event_id == i)
        ):
            fail(409, "This posting belongs to a billing document. Void or reverse it from Invoices.")
        ev = L.reverse(db, u, i, b.date, b.reason)
        audit(db, u, "event.reversed")
        return ev

    return write(request, b, run, fresh=True)


@router.post("/settlements", status_code=201)
def allocate(b: fm.AllocateIn, request: Request):
    def run(db, u):
        sid = L.settle(db, u, b.debit_line, b.credit_line, b.amount, b.date)
        audit(db, u, "settlement.created")
        return {"id": sid, "debit_remaining": s(L.residual(db, b.debit_line)), "credit_remaining": s(L.residual(db, b.credit_line))}

    return write(request, b, run)


@router.post("/settlements/{i:int}/reverse", status_code=201)
def unallocate(i: int, b: fm.ReverseIn, request: Request):
    def run(db, u):
        row = db.execute(select(settlements).where(settlements.c.id == i)).mappings().first()
        if row is None:
            fail(404, "Record not found")
        if row["reverses"] or db.scalar(select(settlements.c.id).where(settlements.c.reverses == i)):
            fail(409, "This allocation was already reversed")
        if row["event_id"]:
            fail(409, "Reverse the receipt or payment that made this allocation instead")
        sid = L.compensate(db, u, dict(row), b.date)
        audit(db, u, "settlement.reversed")
        return {"id": sid}

    return write(request, b, run)


@router.get("/prepaid")
def list_prepaid(ctx=Depends(reader)):
    db, u = ctx
    found = rows(
        db,
        select(prepaid, events.c.number, events.c.description, events.c.effective_date, categories.c.name.label("category"))
        .join(events, events.c.id == prepaid.c.event_id)
        .join(categories, categories.c.id == prepaid.c.category_id)
        .order_by(prepaid.c.id.desc()),
    )
    reversed_ids = set(db.scalars(select(events.c.reverses).where(events.c.reverses.isnot(None))))
    for r in found:
        r.update(L.prepaid_status(db, {**r, "start_month": date.fromisoformat(str(r["start_month"]))}))
        r["reversed"] = r["event_id"] in reversed_ids
    return found


@router.post("/prepaid/{i:int}/recognize", status_code=201)
def recognize_prepaid(i: int, b: fm.RecognizePrepaidIn, request: Request):
    def run(db, u):
        result = L.recognize_prepaid(db, u, i, b.through)
        audit(db, u, "prepaid.recognized")
        return result

    return write(request, b, run)


@router.get("/advances")
def advances(ctx=Depends(reader)):
    db, u = ctx
    adv = L.control_account(db, "advance")
    found = db.execute(
        select(counterparties.c.id, counterparties.c.name, func.sum(lines.c.credit - lines.c.debit))
        .join(counterparties, counterparties.c.id == lines.c.counterparty_id)
        .where(lines.c.account_id == adv["id"])
        .group_by(counterparties.c.id, counterparties.c.name)
    ).all()
    return [{"counterparty_id": i, "name": n, "balance": s(v)} for i, n, v in found if q(v) != 0]


# ---------- transaction queries ----------


def event_select():
    reversal = events.alias("reversal")
    cash = accounts.alias("cash")
    return (
        select(
            events.c.id, events.c.number, events.c.kind, events.c.effective_date, events.c.description,
            events.c.reference, events.c.amount, events.c.treatment, events.c.due_date, events.c.reverses,
            events.c.counterparty_id, events.c.project_id, events.c.cash_account_id, events.c.category_id,
            events.c.request_id, events.c.subscription_id, events.c.prepared_by, events.c.posted_at,
            events.c.source_type, events.c.source_id,
            counterparties.c.name.label("counterparty"), projects.c.name.label("project"),
            cash.c.name.label("cash_account"), categories.c.name.label("category"),
            reversal.c.number.label("reversed_by"), reversal.c.id.label("reversed_by_id"),
        )
        .outerjoin(counterparties, counterparties.c.id == events.c.counterparty_id)
        .outerjoin(projects, projects.c.id == events.c.project_id)
        .outerjoin(cash, cash.c.id == events.c.cash_account_id)
        .outerjoin(categories, categories.c.id == events.c.category_id)
        .outerjoin(reversal, reversal.c.reverses == events.c.id)
    )


def event_filters(kind, start, end, project_id, counterparty_id, account_id, q_):
    cond = []
    if kind:
        cond.append(events.c.kind == kind)
    if start:
        cond.append(events.c.effective_date >= start)
    if end:
        cond.append(events.c.effective_date <= end)
    if project_id:
        cond.append(events.c.project_id == project_id)
    if counterparty_id:
        cond.append(events.c.counterparty_id == counterparty_id)
    if account_id:
        cond.append(
            events.c.id.in_(
                select(entries.c.event_id).join(lines, lines.c.entry_id == entries.c.id).where(lines.c.account_id == account_id)
            )
        )
    if q_:
        cond.append(or_(events.c.number.contains(q_, autoescape=True), events.c.description.contains(q_, autoescape=True), events.c.reference.contains(q_, autoescape=True)))
    return cond


@router.get("/events")
def list_events(
    kind: str | None = None, start: date | None = None, end: date | None = None,
    project_id: int | None = None, counterparty_id: int | None = None, account_id: int | None = None,
    q_: str | None = Query(None, alias="q", max_length=120),
    page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=200), ctx=Depends(reader),
):
    db, u = ctx
    cond = event_filters(kind, start, end, project_id, counterparty_id, account_id, q_)
    total = db.scalar(select(func.count()).select_from(events).where(*cond))
    who = names(db)
    found = rows(db, event_select().where(*cond).order_by(events.c.effective_date.desc(), events.c.id.desc()).limit(size).offset((page - 1) * size))
    for r in found:
        r["prepared_by_name"] = who.get(r["prepared_by"], "")
    return {"items": found, "total": total}


@router.get("/events.csv")
def export_events(
    kind: str | None = None, start: date | None = None, end: date | None = None,
    project_id: int | None = None, ctx=Depends(reader),
):
    db, u = ctx
    cond = event_filters(kind, start, end, project_id, None, None, None)
    found = rows(db, event_select().where(*cond).order_by(events.c.effective_date, events.c.id))
    return csv_response(
        db, u, "masara-transactions.csv",
        ["Number", "Date", "Type", "Description", "Reference", "Amount (AED)", "Counterparty", "Project", "Account", "Category", "Reversed by", "Reverses"],
        [[r["number"], r["effective_date"], r["kind"], r["description"], r["reference"], r["amount"], r["counterparty"] or "", r["project"] or "", r["cash_account"] or "", r["category"] or "", r["reversed_by"] or "", r["reverses"] or ""] for r in found],
        "finance.export.transactions",
    )


@router.get("/events/{i:int}")
def event_detail(i: int, ctx=Depends(reader)):
    db, u = ctx
    found = rows(db, event_select().where(events.c.id == i))
    if not found:
        fail(404, "Record not found")
    ev = found[0]
    ev["prepared_by_name"] = names(db).get(ev["prepared_by"], "")
    cp = counterparties.alias("cp")
    ev["lines"] = rows(
        db,
        select(lines, accounts.c.code, accounts.c.name.label("account"), accounts.c.control,
               cp.c.name.label("counterparty"), projects.c.name.label("project"), categories.c.name.label("category"))
        .join(entries, entries.c.id == lines.c.entry_id)
        .join(accounts, accounts.c.id == lines.c.account_id)
        .outerjoin(cp, cp.c.id == lines.c.counterparty_id)
        .outerjoin(projects, projects.c.id == lines.c.project_id)
        .outerjoin(categories, categories.c.id == lines.c.category_id)
        .where(entries.c.event_id == i)
        .order_by(lines.c.line_no),
    )
    ids = [l["id"] for l in ev["lines"]]
    for l in ev["lines"]:
        if l["control"] in ("receivable", "payable"):
            l["residual"] = s(L.residual(db, l["id"]))
    other = lines.alias("other")
    oe, oev = entries.alias("oe"), events.alias("oev")
    ev["settlements"] = rows(
        db,
        select(settlements, oev.c.number.label("other_number"), oev.c.id.label("other_event_id"))
        .join(other, or_(
            (settlements.c.debit_line.in_(ids)) & (other.c.id == settlements.c.credit_line),
            (settlements.c.credit_line.in_(ids)) & (other.c.id == settlements.c.debit_line),
        ))
        .join(oe, oe.c.id == other.c.entry_id)
        .join(oev, oev.c.id == oe.c.event_id)
        .where(or_(settlements.c.debit_line.in_(ids), settlements.c.credit_line.in_(ids)))
        .order_by(settlements.c.id),
    ) if ids else []
    ev["entry"] = out(db.execute(select(entries).where(entries.c.event_id == i)).mappings().first() or {})
    if ev["reverses"]:
        ev["reverses_number"] = db.scalar(select(events.c.number).where(events.c.id == ev["reverses"]))
    ev["files"] = rows(db, select(finance_files.c.id, finance_files.c.name, finance_files.c.at).where(finance_files.c.event_id == i))
    if ev["request_id"]:
        ev["files"] += rows(db, select(finance_files.c.id, finance_files.c.name, finance_files.c.at).where(finance_files.c.request_id == ev["request_id"]))
    sch = db.execute(select(prepaid).where(prepaid.c.event_id == i)).mappings().first()
    if sch:
        ev["prepaid"] = {**out(sch), **L.prepaid_status(db, dict(sch))}
    return ev


@router.get("/open-items")
def list_open_items(control: str = Query(pattern="^(receivable|payable)$"), counterparty_id: int | None = None, ctx=Depends(reader)):
    db, u = ctx
    return out_items(L.open_items(db, control, counterparty_id))


def out_items(items):
    return [out(i) for i in items]


# ---------- expense requests ----------


def request_row(db, i):
    found = rows(
        db,
        select(expense_requests, categories.c.name.label("category"), categories.c.misc,
               projects.c.name.label("project"), events.c.number.label("event_number"),
               subscriptions.c.name.label("subscription"))
        .join(categories, categories.c.id == expense_requests.c.category_id)
        .outerjoin(projects, projects.c.id == expense_requests.c.project_id)
        .outerjoin(events, events.c.id == expense_requests.c.event_id)
        .outerjoin(subscriptions, subscriptions.c.id == expense_requests.c.subscription_id)
        .where(expense_requests.c.id == i),
    )
    if not found:
        fail(404, "Record not found")
    r = found[0]
    who = names(db)
    r["claimant"] = who.get(r["claimant_id"], "")
    r["decided_by_name"] = who.get(r["decided_by"], "")
    r["self_approved"] = bool(r["decided_by"] and r["decided_by"] == r["claimant_id"])
    return r


def request_log(db, u, rid, action, note=""):
    insert(db, request_events, request_id=rid, actor=u["id"], action=action, note=note[:1000], at=now())
    audit(db, u, "request." + action)


@router.get("/requests")
def list_requests(status: str | None = None, mine: bool = False, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200), ctx=Depends(reader)):
    db, u = ctx
    cond = []
    if status == "open":
        cond.append(expense_requests.c.status.in_(("submitted", "approved")))
    elif status:
        cond.append(expense_requests.c.status == status)
    if mine:
        cond.append(expense_requests.c.claimant_id == u["id"])
    # Drafts are private to their author.
    cond.append(or_(expense_requests.c.status != "draft", expense_requests.c.claimant_id == u["id"]))
    who = names(db)
    total = db.scalar(select(func.count()).select_from(expense_requests).where(*cond))
    found = rows(
        db,
        select(expense_requests, categories.c.name.label("category"), categories.c.misc, projects.c.name.label("project"), events.c.number.label("event_number"))
        .join(categories, categories.c.id == expense_requests.c.category_id)
        .outerjoin(projects, projects.c.id == expense_requests.c.project_id)
        .outerjoin(events, events.c.id == expense_requests.c.event_id)
        .where(*cond)
        .order_by(expense_requests.c.updated_at.desc())
        .limit(size).offset((page - 1) * size),
    )
    for r in found:
        r["claimant"] = who.get(r["claimant_id"], "")
        r["self_approved"] = bool(r["decided_by"] and r["decided_by"] == r["claimant_id"])
    return {"items": found, "total": total}


@router.get("/requests/{i:int}")
def request_detail(i: int, ctx=Depends(reader)):
    db, u = ctx
    r = request_row(db, i)
    if r["status"] == "draft" and r["claimant_id"] != u["id"]:
        fail(404, "Record not found")
    who = names(db)
    r["history"] = rows(db, select(request_events).where(request_events.c.request_id == i).order_by(request_events.c.id))
    for h in r["history"]:
        h["actor_name"] = who.get(h["actor"], "")
    r["files"] = rows(db, select(finance_files.c.id, finance_files.c.name, finance_files.c.at, finance_files.c.uploaded_by).where(finance_files.c.request_id == i))
    return r


def check_request_fields(db, values):
    if "category_id" in values:
        if not L.category(db, values["category_id"])["active"]:
            fail(422, "This expense category is inactive")
    if values.get("project_id"):
        L.project_ok(db, values["project_id"])
    if values.get("expense_date") and values["expense_date"] > today():
        fail(422, "The expense date cannot be in the future")


def ready_to_submit(db, r):
    cat = L.category(db, r["category_id"])
    has_file = db.scalar(select(finance_files.c.id).where(finance_files.c.request_id == r["id"]).limit(1))
    if cat["misc"] and (len((r["description"] or "").strip()) < 10 or not (has_file or r["receipt_note"])):
        fail(422, "Miscellaneous expenses need a description (10+ characters) and a receipt or a documented exception")


@router.post("/requests", status_code=201)
def create_request(b: fm.RequestIn, request: Request):
    def run(db, u):
        values = b.model_dump(exclude={"submit"})
        check_request_fields(db, values)
        rid = insert(db, expense_requests, **values, claimant_id=u["id"], status="draft", created_at=now(), updated_at=now(), version=1)
        request_log(db, u, rid, "created")
        if b.submit:
            ready_to_submit(db, {**values, "id": rid})
            db.execute(expense_requests.update().where(expense_requests.c.id == rid).values(status="submitted", version=2))
            request_log(db, u, rid, "submitted")
        return {"id": rid}

    return write(request, b, run, seat_required=False)


def own_open_request(db, u, i, version):
    r = db.execute(select(expense_requests).where(expense_requests.c.id == i).with_for_update()).mappings().first()
    if r is None or (r["status"] == "draft" and r["claimant_id"] != u["id"]):
        fail(404, "Record not found")
    if r["claimant_id"] != u["id"]:
        fail(403, "Only the claimant can change this request")
    if r["version"] != version:
        fail(409, "This request changed. Refresh before saving.")
    return dict(r)


@router.patch("/requests/{i:int}")
def edit_request(i: int, b: fm.RequestEdit, request: Request):
    def run(db, u):
        r = own_open_request(db, u, i, b.version)
        if r["status"] not in REQUEST_OPEN:
            fail(409, "Only draft or returned requests can be edited")
        values = b.model_dump(exclude_unset=True, exclude={"version"})
        check_request_fields(db, values)
        db.execute(expense_requests.update().where(expense_requests.c.id == i).values(**values, updated_at=now(), version=r["version"] + 1))
        request_log(db, u, i, "edited")
        return {"id": i}

    return write(request, b, run, seat_required=False, keyed=False)


def request_action(i: int, action: str, b: fm.DecisionIn, request: Request):
    seat_required = action in ("approve", "reject", "return")

    def run(db, u):
        if seat_required:
            r = db.execute(select(expense_requests).where(expense_requests.c.id == i).with_for_update()).mappings().first()
            if r is None or r["status"] == "draft":
                fail(404, "Record not found")
            if r["version"] != b.version:
                fail(409, "This request changed. Refresh before deciding.")
            if r["status"] != "submitted":
                fail(409, "Only submitted requests can be decided")
            if action in ("reject", "return") and len(b.note) < 3:
                fail(422, "Give the claimant a reason")
            if action == "approve":
                has_file = db.scalar(select(finance_files.c.id).where(finance_files.c.request_id == i).limit(1))
                if not (has_file or (r["receipt_note"] or "").strip()):
                    fail(422, "Attach the receipt, or record why none exists, before approving")
                if r["claimant_id"] == u["id"] and len(b.note.strip()) < 10:
                    fail(422, "Approving your own request needs a note of at least 10 characters; every founder is notified")
            status = {"approve": "approved", "reject": "rejected", "return": "returned"}[action]
            db.execute(
                expense_requests.update().where(expense_requests.c.id == i).values(
                    status=status, decided_by=u["id"], decided_at=now(), decision_note=b.note,
                    updated_at=now(), version=r["version"] + 1,
                )
            )
            request_log(db, u, i, status, b.note)
            if action == "approve" and r["claimant_id"] == u["id"]:
                audit(db, u, "request.self_approved", f"request:{i}", f"{r['title']} · AED {s(r['amount'])}")
            return {"id": i, "status": status, "self_approved": r["claimant_id"] == u["id"]}
        r = own_open_request(db, u, i, b.version)
        if action == "submit":
            if r["status"] not in REQUEST_OPEN:
                fail(409, "This request was already submitted")
            ready_to_submit(db, r)
            status = "submitted"
        else:
            if r["status"] not in ("draft", "returned", "submitted"):
                fail(409, "A decided request cannot be withdrawn")
            status = "withdrawn"
        db.execute(expense_requests.update().where(expense_requests.c.id == i).values(status=status, updated_at=now(), version=r["version"] + 1))
        request_log(db, u, i, status, b.note)
        return {"id": i, "status": status}

    return write(request, b, run, seat_required=seat_required)


def _action_route(action):
    def route(i: int, b: fm.DecisionIn, request: Request):
        return request_action(i, action, b, request)

    route.__name__ = "request_" + action
    return route


for _action in ("submit", "withdraw", "approve", "reject", "return"):
    router.add_api_route(f"/requests/{{i:int}}/{_action}", _action_route(_action), methods=["POST"])


@router.post("/requests/{i:int}/record", status_code=201)
def record_request(i: int, b: fm.RecordIn, request: Request):
    def run(db, u):
        r = db.execute(select(expense_requests).where(expense_requests.c.id == i).with_for_update()).mappings().first()
        if r is None or r["status"] == "draft":
            fail(404, "Record not found")
        if r["version"] != b.version:
            fail(409, "This request changed. Refresh before recording.")
        if r["status"] != "approved":
            fail(409, "Approve the request before recording it")
        if b.date < r["expense_date"]:
            fail(422, "Record the expense on or after its expense date")
        claimant = names(db).get(r["claimant_id"], "Founder")
        if r["paid_by"] == "claimant":
            if b.treatment != "payable":
                fail(422, "A personal payment is recorded as owed to the founder, then reimbursed")
            cp = L.claimant_for(db, r["claimant_id"], claimant)
        else:
            cp = L.supplier_named(db, r["supplier"]) if r["supplier"] else None
        has_file = db.scalar(select(finance_files.c.id).where(finance_files.c.request_id == i).limit(1))
        generation = db.scalar(select(func.count()).select_from(events).where(events.c.request_id == i, events.c.kind == "expense"))
        ev = post_expense(
            db, u, d=b.date, amount=r["amount"], cat_id=r["category_id"],
            description=f"{r['title']} · {r['description']}".strip(" ·")[:500], reference=b.reference,
            project_id=r["project_id"], treatment=b.treatment, cash_account_id=b.cash_account_id,
            due_date=b.due_date, counterparty_id=cp, prepaid_months=b.prepaid_months,
            prepaid_start=b.prepaid_start, evidence=bool(has_file or r["receipt_note"] or b.reference),
            request_id=i, subscription_id=r["subscription_id"], payload=jsonable_encoder(b),
            base=f"request|{i}|{generation}",
        )
        db.execute(expense_requests.update().where(expense_requests.c.id == i).values(status="recorded", event_id=ev["id"], updated_at=now(), version=r["version"] + 1))
        request_log(db, u, i, "recorded", ev["number"])
        if b.reimburse_from:
            if r["paid_by"] != "claimant":
                fail(422, "Immediate reimbursement applies to personal payments only")
            payment = settlement_payment(
                db, u,
                fm.SettlementIn(
                    date=b.date, cash_account_id=b.reimburse_from, counterparty_id=cp, amount=str(q(r["amount"])),
                    reference=f"REIMB-{ev['number']}", description=f"Reimbursement · {claimant} · {r['title']}"[:500],
                    allocations=[{"line_id": next(l["id"] for l in L.entry_lines(db, ev["id"]) if l["control"] == "payable"), "amount": str(q(r["amount"]))}],
                ),
                "payment",
            )
            ev["reimbursement"] = payment["number"]
            request_log(db, u, i, "reimbursed", payment["number"])
        audit(db, u, "expense.posted")
        return ev

    return write(request, b, run)


# ---------- founder reimbursements ----------


def owed_to_founders(db):
    """Open amounts the company owes each founder for personal payments (payable items on their claimant account)."""
    who = dict(db.execute(select(users.c.id, users.c.name).where(users.c.founder == True, users.c.active == True)).all())
    claimants = dict(db.execute(select(counterparties.c.user_id, counterparties.c.id).where(counterparties.c.kind == "claimant", counterparties.c.user_id.isnot(None))).all())
    out_ = []
    for uid, name in sorted(who.items()):
        cp = claimants.get(uid)
        items = [r for r in L.open_items(db, "payable", cp) if r["side"] == "credit"] if cp else []
        on_account = sum((Decimal(r["residual"]) for r in L.open_items(db, "payable", cp) if r["side"] == "debit"), ZERO) if cp else ZERO
        reversed_ids = select(events.c.reverses).where(events.c.reverses.isnot(None))
        reimbursed = db.scalar(
            select(func.coalesce(func.sum(lines.c.debit), 0)).join(entries, entries.c.id == lines.c.entry_id).join(events, events.c.id == entries.c.event_id)
            .where(lines.c.counterparty_id == cp, lines.c.account_id == L.control_account(db, "payable")["id"], events.c.kind == "payment",
                   events.c.id.notin_(reversed_ids))
        ) if cp else ZERO
        out_.append({
            "user_id": uid, "name": name, "counterparty_id": cp,
            "outstanding": s(sum((Decimal(r["residual"]) for r in items), ZERO) - on_account),
            "reimbursed_to_date": s(reimbursed),
            "items": [{k: r[k] for k in ("id", "number", "effective_date", "description", "original", "residual", "due_date")} for r in items],
        })
    return out_


@router.get("/reimbursements")
def reimbursements(ctx=Depends(reader)):
    db, u = ctx
    found = owed_to_founders(db)
    return {"founders": found, "total_outstanding": s(sum((Decimal(f["outstanding"]) for f in found), ZERO))}


@router.post("/reimbursements", status_code=201)
def reimburse(b: fm.ReimburseIn, request: Request):
    """Pay a founder back, fully or partly. Allocates to their open items, oldest first; never more than owed.

    The expense was recognised once when the request was recorded; this only settles the payable."""
    def run(db, u):
        if not db.scalar(select(users.c.id).where(users.c.id == b.user_id, users.c.founder == True, users.c.active == True)):
            fail(404, "Founder not found")
        cp = db.scalar(select(counterparties.c.id).where(counterparties.c.kind == "claimant", counterparties.c.user_id == b.user_id))
        items = [r for r in L.open_items(db, "payable", cp, as_of=b.date) if r["side"] == "credit"] if cp else []
        items = [dict(r, residual=L.capacity(db, r["id"], b.date)) for r in items]
        items = [r for r in items if r["residual"] > 0]
        if b.line_ids:
            wanted = set(b.line_ids)
            items = [r for r in items if r["id"] in wanted]
            if len(items) != len(wanted):
                fail(422, "Choose only this founder's open reimbursement items")
        owed = sum((Decimal(r["residual"]) for r in items), ZERO)
        if not items or owed <= 0:
            fail(409, "Nothing is owed to this founder")
        if b.amount > owed:
            fail(422, f"The amount exceeds what is owed (AED {s(owed)})")
        left, allocations = b.amount, []
        for r in items:
            if left <= 0:
                break
            part = min(left, Decimal(r["residual"]))
            allocations.append({"line_id": r["id"], "amount": str(q(part))})
            left -= part
        name = names(db).get(b.user_id, "Founder")
        ev = settlement_payment(
            db, u,
            fm.SettlementIn(date=b.date, cash_account_id=b.cash_account_id, counterparty_id=cp, amount=str(q(b.amount)),
                            reference=b.reference, description=f"Reimbursement · {name}"[:500], allocations=allocations),
            "payment",
        )
        audit(db, u, "reimbursement.paid", f"user:{b.user_id}", f"{ev['number']} · AED {s(b.amount)}")
        ev["outstanding"] = s(owed - b.amount)
        return ev

    return write(request, b, run)


# ---------- transparency ----------


def transparency_feed(db, days=30, limit=None):
    """Seat-holder actions every founder should see: self-approved requests, manual journals and
    opening balances, reversals of events and of allocations. Credit notes are billing documents,
    not manual journals."""
    since = today() - timedelta(days=days)
    who = names(db)
    items = []
    for r in db.execute(
        select(expense_requests.c.id, expense_requests.c.title, expense_requests.c.amount, expense_requests.c.decided_by, expense_requests.c.decided_at)
        .where(expense_requests.c.decided_by == expense_requests.c.claimant_id, expense_requests.c.status.in_(("approved", "recorded")),
               expense_requests.c.decided_at >= since)
    ).mappings():
        items.append({"kind": "self_approved", "at": r["decided_at"].isoformat(), "actor": who.get(r["decided_by"], ""),
                      "summary": f"Approved own request · {r['title']} · AED {s(r['amount'])}", "request_id": r["id"]})
    for r in db.execute(
        select(events.c.id, events.c.number, events.c.kind, events.c.description, events.c.reverses, entries.c.posted_by, entries.c.posted_at)
        .join(entries, entries.c.event_id == events.c.id)
        .where(or_(events.c.kind.in_(("journal", "opening")), events.c.reverses.isnot(None)), entries.c.posted_at >= since,
               or_(events.c.kind != "journal", events.c.treatment != "credit_note"))
    ).mappings():
        kind = "reversal" if r["reverses"] else ("manual_journal" if r["kind"] == "journal" else "opening_balance")
        label = {"reversal": "Reversed an event", "manual_journal": "Posted a manual journal", "opening_balance": "Posted opening balances"}[kind]
        items.append({"kind": kind, "at": r["posted_at"].isoformat(), "actor": who.get(r["posted_by"], ""),
                      "summary": f"{label} · {r['number']} · {r['description']}"[:200], "event_id": r["id"]})
    for r in db.execute(
        select(settlements.c.id, settlements.c.amount, settlements.c.actor, settlements.c.created_at)
        .where(settlements.c.reverses.isnot(None), settlements.c.event_id.is_(None), settlements.c.created_at >= since)
    ).mappings():
        items.append({"kind": "allocation_reversal", "at": r["created_at"].isoformat(), "actor": who.get(r["actor"], ""),
                      "summary": f"Reversed an allocation · AED {s(r['amount'])}"})
    items.sort(key=lambda x: x["at"], reverse=True)
    return items[:limit] if limit else items


def transparency_summary(db):
    items = transparency_feed(db)
    week = (now() - timedelta(days=7)).isoformat()
    counts = {}
    for i in items:
        counts[i["kind"]] = counts.get(i["kind"], 0) + 1
    return {"items": items[:25], "counts": counts, "total": len(items), "recent": sum(1 for i in items if i["at"] >= week)}


# ---------- files ----------


def upload_target(db, u, request_id=None, event_id=None):
    if request_id is not None:
        row = db.execute(select(expense_requests.c.claimant_id, expense_requests.c.status)
                         .where(expense_requests.c.id == request_id)).first()
        if row is None or (row.status == "draft" and row.claimant_id != u["id"]):
            fail(404, "Record not found")
        if row.claimant_id != u["id"] and not u["canWriteFinance"]:
            record(db, "finance.write.denied", u["id"], f"request:{request_id}", "upload")
            db.commit()
            fail(403, "Only the claimant or the finance founder can attach evidence")
        if row.status in ("rejected", "withdrawn"):
            fail(409, "This request is closed")
    if event_id is not None:
        if not u["canWriteFinance"] or (u["mfaRequired"] and not u["mfaEnabled"]):
            record(db, "finance.write.denied", u["id"], f"event:{event_id}", "upload")
            db.commit()
            fail(403, "Only the designated finance founder can do this")
        if not db.scalar(select(events.c.id).where(events.c.id == event_id)):
            fail(404, "Record not found")


def authenticated(request: Request, request_id=None, event_id=None):
    """Session, origin, CSRF, founder and target authority checks before any upload byte is read or scanned."""
    with Session(engine) as db:
        u = identity(db, request, True)
        if not u["founder"]:
            record(db, "finance.write.denied", u["id"])
            db.commit()
            fail(403, "Founder access required")
        from .crm import command_key

        upload_target(db, u, request_id, event_id)
        command_key(request)
        db.commit()


async def read_upload(request: Request, request_id=None, event_id=None):
    from starlette.concurrency import run_in_threadpool
    from .crm_files import read_upload as read_checked

    await run_in_threadpool(authenticated, request, request_id, event_id)
    name, content, _ = await read_checked(request)
    return name, content


@router.post("/requests/{i:int}/files", status_code=201)
async def upload_request_file(i: int, request: Request):
    name, content = await read_upload(request, request_id=i)
    digest = hashlib.sha256(content).hexdigest()

    def run(db, u):
        upload_target(db, u, request_id=i)
        f = insert(db, finance_files, request_id=i, name=name, sha256=digest, content=content, uploaded_by=u["id"], at=now())
        request_log(db, u, i, "receipt.attached", name)
        return {"id": f}

    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(write, request, [i, name, digest], run, False)


@router.post("/events/{i:int}/files", status_code=201)
async def upload_event_file(i: int, request: Request):
    name, content = await read_upload(request, event_id=i)
    digest = hashlib.sha256(content).hexdigest()

    def run(db, u):
        upload_target(db, u, event_id=i)
        f = insert(db, finance_files, event_id=i, name=name, sha256=digest, content=content, uploaded_by=u["id"], at=now())
        audit(db, u, "evidence.attached")
        return {"id": f}

    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(write, request, [i, name, digest], run)


@router.get("/files/{i:int}")
def download(i: int, ctx=Depends(reader)):
    from .crm_files import TYPES

    db, u = ctx
    row = db.execute(select(finance_files).where(finance_files.c.id == i)).mappings().first()
    if row is None:
        fail(404, "Record not found")
    if row["request_id"]:
        r = db.execute(select(expense_requests.c.status, expense_requests.c.claimant_id).where(expense_requests.c.id == row["request_id"])).first()
        if r.status == "draft" and r.claimant_id != u["id"]:
            fail(404, "Record not found")
    from .crm_files import verified

    data = verified(row)
    record(db, "finance.file.downloaded", u["id"], f"finance_file:{i}", row["name"][:200])
    return Response(
        data,
        media_type=TYPES[Path(row["name"]).suffix.lower()],
        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["name"], safe=""), "X-Content-Type-Options": "nosniff"},
    )


# ---------- banking and reconciliation ----------


@router.get("/statements")
def list_statements(account_id: int | None = None, ctx=Depends(reader)):
    db, u = ctx
    stmt = (
        select(statements, accounts.c.name.label("account"), accounts.c.code)
        .join(accounts, accounts.c.id == statements.c.account_id)
        .order_by(statements.c.end_date.desc(), statements.c.id.desc())
    )
    if account_id:
        stmt = stmt.where(statements.c.account_id == account_id)
    found = rows(db, stmt)
    for r in found:
        r["lines"] = db.scalar(select(func.count()).select_from(bank_lines).where(bank_lines.c.statement_id == r["id"]))
        r["matched"] = db.scalar(
            select(func.count()).select_from(match_members)
            .join(bank_lines, bank_lines.c.id == match_members.c.bank_line_id)
            .where(bank_lines.c.statement_id == r["id"], match_members.c.active_key.isnot(None))
        )
    return found


@router.post("/statements", status_code=201)
def import_statement(b: fm.StatementIn, request: Request):
    def run(db, u):
        L.cash_account(db, b.account_id)
        if b.end_date < b.start_date or b.end_date > today():
            fail(422, "Check the statement dates")
        closed = L.last_closed(db)
        if closed and b.start_date <= closed:
            fail(409, f"Statements must start after the last closed period (through {closed.isoformat()}). Reconcile in the open period.")
        if any(not (b.start_date <= l.date <= b.end_date) for l in b.lines):
            fail(422, "Every statement line must fall within the statement dates")
        if any(l.amount == 0 for l in b.lines):
            fail(422, "Statement lines need a non-zero amount")
        total = sum((l.amount for l in b.lines), Decimal(0))
        if q(b.opening + total) != q(b.closing):
            fail(422, f"Opening AED {s(b.opening)} plus lines AED {s(total)} does not equal closing AED {s(b.closing)}")
        prev = db.execute(
            select(statements).where(statements.c.account_id == b.account_id).order_by(statements.c.end_date.desc()).limit(1)
        ).mappings().first()
        if prev:
            if b.start_date <= prev["end_date"]:
                fail(422, f"Statements must follow on from {prev['reference']} (ended {prev['end_date']})")
            if q(prev["closing"]) != q(b.opening):
                fail(422, f"Opening balance must equal the previous closing balance AED {s(prev['closing'])}")
        if db.scalar(select(statements.c.id).where(statements.c.account_id == b.account_id, statements.c.reference == b.reference)):
            fail(409, "This statement was already imported")
        sid = insert(
            db, statements, account_id=b.account_id, reference=b.reference, start_date=b.start_date, end_date=b.end_date,
            opening=q(b.opening), closing=q(b.closing), status="open", imported_by=u["id"], imported_at=now(),
        )
        if b.lines:
            db.execute(
                bank_lines.insert(),
                [dict(statement_id=sid, account_id=b.account_id, seq=n, value_date=l.date, description=l.description, reference=l.reference, amount=q(l.amount)) for n, l in enumerate(b.lines, 1)],
            )
        audit(db, u, "statement.imported")
        return {"id": sid}

    return write(request, b, run)


def statement_row(db, i, lock=False):
    stmt = select(statements).where(statements.c.id == i)
    r = db.execute(stmt.with_for_update() if lock else stmt).mappings().first()
    if r is None:
        fail(404, "Record not found")
    return dict(r)


def uncleared(db, account_id, end: date):
    matched = select(match_members.c.cash_line_id).where(match_members.c.active_key.isnot(None), match_members.c.cash_line_id.isnot(None))
    return rows(
        db,
        select(lines.c.id, lines.c.debit, lines.c.credit, lines.c.memo, entries.c.effective_date, events.c.number, events.c.kind, events.c.description, events.c.reference)
        .join(entries, entries.c.id == lines.c.entry_id)
        .join(events, events.c.id == entries.c.event_id)
        .where(lines.c.account_id == account_id, entries.c.effective_date <= end, events.c.kind != "opening", lines.c.id.notin_(matched))
        .order_by(entries.c.effective_date, lines.c.id),
    )


def reconciliation(db, st):
    end = st["end_date"]
    book = L.cash_balance(db, end, [st["account_id"]])
    pending = uncleared(db, st["account_id"], end)
    pending_total = sum((Decimal(r["debit"]) - Decimal(r["credit"]) for r in pending), ZERO)
    unmatched_bank = db.scalar(
        select(func.count()).select_from(bank_lines).where(
            bank_lines.c.statement_id == st["id"],
            bank_lines.c.id.notin_(select(match_members.c.bank_line_id).where(match_members.c.active_key.isnot(None), match_members.c.bank_line_id.isnot(None))),
        )
    )
    adjusted = book - pending_total
    return {
        "book_balance": s(book),
        "uncleared_total": s(pending_total),
        "adjusted_book_balance": s(adjusted),
        "statement_closing": s(st["closing"]),
        "difference": s(adjusted - q(st["closing"])),
        "unmatched_bank_lines": unmatched_bank,
        "ready": unmatched_bank == 0 and adjusted == q(st["closing"]),
        "uncleared": pending,
    }


@router.get("/statements/{i:int}")
def statement_detail(i: int, ctx=Depends(reader)):
    db, u = ctx
    st = statement_row(db, i)
    result = out(st)
    result["account"] = L.account(db, st["account_id"])["name"]
    active = match_members.c.active_key.isnot(None)
    result["lines"] = rows(
        db,
        select(bank_lines, match_members.c.match_id)
        .outerjoin(match_members, (match_members.c.bank_line_id == bank_lines.c.id) & active)
        .where(bank_lines.c.statement_id == i)
        .order_by(bank_lines.c.seq),
    )
    mids = select(matches.c.id).where(matches.c.statement_id == i, matches.c.released_at.is_(None))
    result["matches"] = []
    for m in db.scalars(mids):
        members = db.execute(select(match_members).where(match_members.c.match_id == m)).mappings().all()
        result["matches"].append({
            "id": m,
            "bank_line_ids": [x["bank_line_id"] for x in members if x["bank_line_id"]],
            "cash_line_ids": [x["cash_line_id"] for x in members if x["cash_line_id"]],
        })
    matched_cash = {c for m in result["matches"] for c in m["cash_line_ids"]}
    result["matched_cash"] = rows(
        db,
        select(lines.c.id, lines.c.debit, lines.c.credit, entries.c.effective_date, events.c.number, events.c.description)
        .join(entries, entries.c.id == lines.c.entry_id)
        .join(events, events.c.id == entries.c.event_id)
        .where(lines.c.id.in_(matched_cash)),
    ) if matched_cash else []
    result["summary"] = st["summary"] if st["status"] == "finalized" else reconciliation(db, st)
    return result


@router.post("/statements/{i:int}/matches", status_code=201)
def create_match(i: int, b: fm.MatchIn, request: Request):
    def run(db, u):
        st = statement_row(db, i, lock=True)
        if st["status"] != "open":
            fail(409, "This reconciliation is finalized")
        if not b.cash_line_ids or len(set(b.bank_line_ids)) != len(b.bank_line_ids) or len(set(b.cash_line_ids)) != len(b.cash_line_ids):
            fail(422, "Select ledger lines (and the statement lines they explain)")
        bank_total = ZERO
        for bid in b.bank_line_ids:
            bl = db.execute(select(bank_lines).where(bank_lines.c.id == bid)).mappings().first()
            if bl is None or bl["statement_id"] != i:
                fail(422, "A statement line belongs to another statement")
            bank_total += q(bl["amount"])
        cash_total = ZERO
        for cid in b.cash_line_ids:
            cl = L.line_with_entry(db, cid)
            if cl["account_id"] != st["account_id"]:
                fail(422, "A ledger line belongs to another account")
            if cl["effective_date"] > st["end_date"]:
                fail(422, "A ledger line is dated after the statement")
            cash_total += cl["debit"] - cl["credit"]
        if not b.bank_line_ids and cash_total != 0:
            fail(422, "Ledger lines matched without statement lines must net to zero")
        if bank_total != cash_total:
            fail(422, f"Statement lines total AED {s(bank_total)} but ledger lines total AED {s(cash_total)}")
        mid = insert(db, matches, statement_id=i, created_by=u["id"], created_at=now())
        try:
            for bid in b.bank_line_ids:
                insert(db, match_members, match_id=mid, bank_line_id=bid, active_key=f"b{bid}")
            for cid in b.cash_line_ids:
                insert(db, match_members, match_id=mid, cash_line_id=cid, active_key=f"c{cid}")
        except Exception as err:
            if "Duplicate" in str(err):
                fail(409, "A selected line is already matched")
            raise
        audit(db, u, "reconciliation.matched")
        return {"id": mid}

    return write(request, b, run)


@router.post("/matches/{i:int}/release")
def release_match(i: int, request: Request):
    def run(db, u):
        m = db.execute(select(matches).where(matches.c.id == i)).mappings().first()
        if m is None or m["released_at"]:
            fail(404, "Record not found")
        if statement_row(db, m["statement_id"], lock=True)["status"] != "open":
            fail(409, "A finalized reconciliation cannot change")
        db.execute(matches.update().where(matches.c.id == i).values(released_at=now(), released_by=u["id"]))
        db.execute(match_members.update().where(match_members.c.match_id == i).values(active_key=None))
        audit(db, u, "reconciliation.unmatched")
        return {"id": i}

    return write(request, {"release": i}, run, keyed=False)


@router.post("/statements/{i:int}/finalize")
def finalize_statement(i: int, request: Request):
    def run(db, u):
        st = statement_row(db, i, lock=True)
        if st["status"] != "open":
            fail(409, "This reconciliation is already finalized")
        prior = db.scalar(select(statements.c.id).where(statements.c.account_id == st["account_id"], statements.c.status == "open", statements.c.end_date < st["start_date"]))
        if prior:
            fail(409, "Finalize earlier statements for this account first")
        summary = reconciliation(db, st)
        if summary["unmatched_bank_lines"]:
            fail(409, f"{summary['unmatched_bank_lines']} statement line(s) are not matched. Record any fees or interest, then match them.")
        if not summary["ready"]:
            fail(409, f"Adjusted book balance differs from the statement by AED {summary['difference']}")
        db.execute(statements.update().where(statements.c.id == i).values(status="finalized", finalized_by=u["id"], finalized_at=now(), summary=jsonable_encoder(summary)))
        audit(db, u, "reconciliation.finalized")
        return {"id": i, "summary": summary}

    return write(request, {"finalize": i}, run, keyed=False)


# ---------- periods ----------


def statement_gaps(db, start: date, end: date):
    from migrations.release_0012 import BANK_GAPS

    return [f"{row.code}: coverage required from {row.first_gap} to {end}" for row in db.execute(text(BANK_GAPS), {"start": start, "end": end})]


@router.post("/periods/{i:int}/close")
def close_period(i: int, request: Request):
    def run(db, u):
        p = db.execute(select(periods).where(periods.c.id == i)).mappings().first()
        if p is None:
            fail(404, "Record not found")
        if p["end_date"] >= today():
            fail(409, "A period can be closed only after it ends")
        end = p["end_date"]
        tb = L.trial_balance(db, p["start_date"], end)
        gaps = statement_gaps(db, p["start_date"], end)
        prepaid_due = L.unrecognized_prepaid(db, end)
        checks = {
            "trial_balance_balanced": tb["balanced"],
            "receivables_tie_out": L.control_tie_out(db, "receivable", end)["ties"],
            "payables_tie_out": L.control_tie_out(db, "payable", end)["ties"],
            "bank_statements_finalized": not gaps,
            "prepaid_recognized": not prepaid_due,
            "totals": tb["totals"],
        }
        warnings = []
        pending = db.scalar(select(func.count()).select_from(expense_requests).where(expense_requests.c.status.in_(("submitted", "approved")), expense_requests.c.expense_date <= end))
        if pending:
            warnings.append(f"{pending} expense request(s) dated in or before this period are not yet recorded")
        checks["warnings"] = warnings
        problems = []
        if not checks["trial_balance_balanced"]:
            problems.append("the trial balance does not balance")
        if not (checks["receivables_tie_out"] and checks["payables_tie_out"]):
            problems.append("receivable or payable open items do not tie to their control accounts at the period end")
        if gaps:
            problems.append("finalized bank statements do not cover the whole period (" + "; ".join(gaps) + ")")
        if prepaid_due:
            problems.append(f"{len(prepaid_due)} prepaid schedule(s) have months due for recognition")
        if problems:
            fail(409, "Close checks failed: " + "; ".join(problems) + ".")
        import json
        from sqlalchemy import text as sql
        from sqlalchemy.exc import DBAPIError

        try:
            db.execute(sql("CALL close_period(:p, :u, :c)"), {"p": i, "u": u["id"], "c": json.dumps(jsonable_encoder(checks))})
        except DBAPIError as err:
            L.gateway_error(err)
        audit(db, u, "period.closed")
        return {"id": i, "checks": checks}

    return write(request, {"close": i}, run, keyed=False, fresh=True)


# ---------- reports ----------

REPORTS = (
    "trial-balance", "profit-and-loss", "balance-sheet", "cash-flow", "general-ledger",
    "aging-receivables", "aging-payables", "expense-breakdown", "project-profitability",
)


def report_data(db, kind, start, end, as_of, account_id, project_id):
    t = today()
    end = end or t
    start = start or end.replace(day=1)
    as_of = as_of or t
    if start > end:
        fail(422, "Start must be on or before end")
    if kind == "trial-balance":
        return L.trial_balance(db, start, end)
    if kind == "profit-and-loss":
        data = L.profit_and_loss(db, start, end, project_id)
        data["trend"] = L.monthly_trend(db, end, 6)
        return data
    if kind == "balance-sheet":
        return L.balance_sheet(db, as_of)
    if kind == "cash-flow":
        return L.cash_flow(db, start, end)
    if kind == "general-ledger":
        if not account_id:
            fail(422, "Choose an account")
        return L.general_ledger(db, account_id, start, end)
    if kind == "aging-receivables":
        return L.aging(db, "receivable", as_of)
    if kind == "aging-payables":
        return L.aging(db, "payable", as_of)
    if kind == "expense-breakdown":
        return L.expense_breakdown(db, start, end)
    if kind == "project-profitability":
        return L.project_profitability(db, start, end)
    fail(404, "Unknown report")


def provisional(db, end):
    closed = L.last_closed(db)
    return not closed or end > closed


def report_rows(kind, d):
    if kind == "trial-balance":
        head = ["Code", "Account", "Opening Dr", "Opening Cr", "Debit", "Credit", "Closing Dr", "Closing Cr"]
        body = [[r["code"], r["name"], r["opening_debit"], r["opening_credit"], r["debit"], r["credit"], r["closing_debit"], r["closing_credit"]] for r in d["rows"]]
        t = d["totals"]
        body.append(["", "Total", t["opening_debit"], t["opening_credit"], t["debit"], t["credit"], t["closing_debit"], t["closing_credit"]])
        return head, body
    if kind == "profit-and-loss":
        body = [["Income", "", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["income"]] + [["", "Total income", d["total_income"]]]
        body += [["Direct costs", "", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["direct_costs"]] + [["", "Gross profit", d["gross_profit"]]]
        body += [["Operating expenses", "", ""]] + [[r["code"], r["name"], r["amount"]] for r in d["operating_expenses"]]
        body += [["", "Total expenses", d["total_expenses"]], ["", "Net profit", d["net_profit"]]]
        return ["Code", "Line", "Amount (AED)"], body
    if kind == "balance-sheet":
        body = []
        for key, label in (("current_assets", "Current assets"), ("non_current_assets", "Non-current assets"), ("current_liabilities", "Current liabilities"), ("non_current_liabilities", "Non-current liabilities"), ("equity", "Equity")):
            body.append([label, "", ""])
            body += [[r["code"], r["name"], r["amount"]] for r in d[key]]
        body += [["", "Total assets", d["total_assets"]], ["", "Total liabilities and equity", d["total_liabilities_and_equity"]]]
        return ["Code", "Line", "Amount (AED)"], body
    if kind == "cash-flow":
        body = [["Opening cash", "", "", d["opening_cash"]]]
        body += [[k.title(), d[k]["inflows"], d[k]["outflows"], d[k]["net"]] for k in ("operating", "investing", "financing")]
        body += [["Net change", "", "", d["net_change"]], ["Closing cash", "", "", d["closing_cash"]], ["Internal transfers (excluded)", d["internal_transfers"], "", ""]]
        return ["Activity", "Inflows (AED)", "Outflows (AED)", "Net (AED)"], body
    if kind == "general-ledger":
        body = [["", d["start"], "Opening balance", "", "", "", d["opening"]]]
        body += [[r["number"], r["effective_date"], r["description"], r["counterparty"] or "", r["debit"], r["credit"], r["balance"]] for r in d["rows"]]
        body.append(["", d["end"], "Closing balance", "", d["debit"], d["credit"], d["closing"]])
        return ["Number", "Date", "Description", "Counterparty", "Debit", "Credit", "Balance (Dr+)"], body
    if kind.startswith("aging"):
        body = [[i["number"], i["counterparty"], i["effective_date"], i["due_date"] or "", i["bucket"], i["days_overdue"], i["residual"]] for i in d["items"]]
        body += [["Unapplied", i["counterparty"], i["effective_date"], "", "unapplied", "", i["residual"]] for i in d["unapplied"]]
        return ["Number", "Counterparty", "Date", "Due", "Bucket", "Days overdue", "Open (AED)"], body
    if kind == "expense-breakdown":
        return ["Category", "Accounts", "Amount (AED)"], [[r["category"], "; ".join(r["accounts"]), r["amount"]] for r in d["rows"]] + [["Total", "", d["total"]]]
    if kind == "project-profitability":
        return ["Project", "Income (AED)", "Costs (AED)", "Margin (AED)"], [[r["project"], r["income"], r["costs"], r["margin"]] for r in d["rows"]] + [["Total", d["total_income"], d["total_costs"], d["total_margin"]]]
    fail(404, "Unknown report")


@router.get("/reports/{kind}.csv")
def report_csv(kind: str, start: date | None = None, end: date | None = None, as_of: date | None = None,
               account_id: int | None = None, project_id: int | None = None, ctx=Depends(reader)):
    db, u = ctx
    if kind not in REPORTS:
        fail(404, "Unknown report")
    d = jsonable_encoder(report_data(db, kind, start, end, as_of, account_id, project_id))
    head, body = report_rows(kind, d)
    cutoff = d.get("end") or d.get("as_of")
    body.append([])
    body.append([f"AED · Asia/Dubai · data to {cutoff} · {'Provisional (open period)' if provisional(db, date.fromisoformat(cutoff)) else 'Closed period'}"])
    return csv_response(db, u, f"masara-{kind}-{cutoff}.csv", head, body, "finance.export." + kind)


@router.get("/reports/{kind}")
def report(kind: str, start: date | None = None, end: date | None = None, as_of: date | None = None,
           account_id: int | None = None, project_id: int | None = None, ctx=Depends(reader)):
    db, u = ctx
    if kind not in REPORTS:
        fail(404, "Unknown report")
    data = jsonable_encoder(report_data(db, kind, start, end, as_of, account_id, project_id))
    cutoff = date.fromisoformat(data.get("end") or data.get("as_of"))
    data.update(kind=kind, currency="AED", timezone="Asia/Dubai", provisional=provisional(db, cutoff), generated_at=now().isoformat() + "Z")
    return data


# ---------- subscriptions and renewals ----------

OFFSETS = (30, 15, 7, 1)


def monthly_equivalent(amount, cadence):
    return q(Decimal(amount) / L.CADENCE_MONTHS[cadence])


def notices_due(renewal, t):
    """30/15/7/1-day renewal notices already due for this renewal date. Derived on read: GET routes write nothing."""
    return sorted((o for o in OFFSETS if renewal - timedelta(days=o) <= t), reverse=True)


def renewal_alerts(db):
    t = today()
    found = rows(
        db,
        select(subscriptions, categories.c.name.label("category"))
        .join(categories, categories.c.id == subscriptions.c.category_id)
        .where(subscriptions.c.status == "active", subscriptions.c.renewal_date <= t + timedelta(days=30))
        .order_by(subscriptions.c.renewal_date),
    )
    for r in found:
        d = date.fromisoformat(str(r["renewal_date"]))
        r["days_left"] = (d - t).days
        notices = notices_due(d, t)
        r["notices"] = notices
        r["stage"] = "expired" if r["days_left"] < 0 else (f"{min(notices)}-day notice" if notices else "upcoming")
    return found


def subscription_rows(db, *cond):
    who = names(db)
    found = rows(
        db,
        select(subscriptions, categories.c.name.label("category"), projects.c.name.label("project"))
        .join(categories, categories.c.id == subscriptions.c.category_id)
        .outerjoin(projects, projects.c.id == subscriptions.c.project_id)
        .where(*cond)
        .order_by(subscriptions.c.status, subscriptions.c.renewal_date),
    )
    t = today()
    for r in found:
        r["owner"] = who.get(r["owner_id"], "")
        r["days_left"] = (date.fromisoformat(str(r["renewal_date"])) - t).days
        r["monthly_estimate"] = s(monthly_equivalent(r["amount"], r["cadence"]))
        paid = db.execute(
            select(func.count(), func.coalesce(func.sum(events.c.amount), 0), func.max(events.c.effective_date)).where(
                events.c.subscription_id == r["id"], events.c.kind == "expense",
                events.c.id.notin_(select(events.c.reverses).where(events.c.reverses.isnot(None))),
            )
        ).first()
        # Expensed means recognized in profit and loss: amounts still held as a prepaid asset are excluded.
        held = ZERO
        for sch in db.execute(select(prepaid).join(events, events.c.id == prepaid.c.event_id).where(
                events.c.subscription_id == r["id"], events.c.id.notin_(select(events.c.reverses).where(events.c.reverses.isnot(None))))).mappings():
            held += Decimal(L.prepaid_status(db, sch)["remaining"])
        r["payments"], r["paid_total"], r["last_paid"] = paid[0], s(q(paid[1]) - held), paid[2].isoformat() if paid[2] else None
        r["prepaid_held"] = s(held)
        r["open_request"] = db.scalar(
            select(expense_requests.c.id).where(expense_requests.c.subscription_id == r["id"], expense_requests.c.status.in_(("submitted", "approved")))
        )
    return found


@router.get("/subscriptions")
def list_subscriptions(ctx=Depends(reader)):
    db, u = ctx
    found = subscription_rows(db)
    active = [r for r in found if r["status"] == "active"]
    return {
        "items": found,
        "estimated_monthly": s(sum((Decimal(r["monthly_estimate"]) for r in active), ZERO)),
        "estimated_annual": s(sum((Decimal(r["monthly_estimate"]) * 12 for r in active), ZERO)),
        "due_30": sum(1 for r in active if r["days_left"] <= 30),
        "alerts": renewal_alerts(db),
    }


def owner_ok(db, uid):
    if not db.scalar(select(users.c.id).where(users.c.id == uid, users.c.founder == True, users.c.active == True)):
        fail(422, "Select an active founder")


@router.post("/subscriptions", status_code=201)
def create_subscription(b: fm.SubscriptionIn, request: Request):
    def run(db, u):
        L.category(db, b.category_id)
        owner_ok(db, b.owner_id)
        L.project_ok(db, b.project_id)
        i = insert(db, subscriptions, **b.model_dump(), status="active", created_at=now(), updated_at=now(), version=1)
        audit(db, u, "subscription.created")
        return {"id": i}

    return write(request, b, run)


@router.patch("/subscriptions/{i:int}")
def edit_subscription(i: int, b: fm.SubscriptionEdit, request: Request):
    def run(db, u):
        r = db.execute(select(subscriptions).where(subscriptions.c.id == i)).mappings().first()
        if r is None:
            fail(404, "Record not found")
        if r["version"] != b.version:
            fail(409, "This subscription changed. Refresh before saving.")
        values = b.model_dump(exclude_unset=True, exclude={"version"})
        if "category_id" in values:
            L.category(db, values["category_id"])
        if "owner_id" in values:
            owner_ok(db, values["owner_id"])
        if values.get("project_id"):
            L.project_ok(db, values["project_id"])
        db.execute(subscriptions.update().where(subscriptions.c.id == i).values(**values, updated_at=now(), version=r["version"] + 1))
        audit(db, u, "subscription.updated")
        return {"id": i}

    return write(request, b, run, keyed=False)


@router.post("/subscriptions/{i:int}/renew")
def renew_subscription(i: int, b: fm.RenewIn, request: Request):
    """Advance the renewal date one cycle. Never creates an expense or posting."""

    def run(db, u):
        r = db.execute(select(subscriptions).where(subscriptions.c.id == i)).mappings().first()
        if r is None:
            fail(404, "Record not found")
        if r["version"] != b.version:
            fail(409, "This subscription changed. Refresh before saving.")
        if r["status"] != "active":
            fail(409, "Only active subscriptions renew")
        nxt = L.add_months(r["renewal_date"], L.CADENCE_MONTHS[r["cadence"]])
        db.execute(subscriptions.update().where(subscriptions.c.id == i).values(renewal_date=nxt, updated_at=now(), version=r["version"] + 1))
        audit(db, u, "subscription.renewed")
        return {"id": i, "renewal_date": nxt.isoformat()}

    return write(request, b, run, keyed=False)


@router.post("/subscriptions/{i:int}/request-payment", status_code=201)
def subscription_payment_request(i: int, b: fm.PaymentRequestIn, request: Request):
    """Any founder may ask finance to pay a renewal. It becomes a submitted expense request."""

    def run(db, u):
        r = db.execute(select(subscriptions).where(subscriptions.c.id == i)).mappings().first()
        if r is None:
            fail(404, "Record not found")
        if db.scalar(select(expense_requests.c.id).where(expense_requests.c.subscription_id == i, expense_requests.c.status.in_(("submitted", "approved")))):
            fail(409, "A payment request for this subscription is already awaiting finance")
        amount = b.amount or q(r["amount"])
        if amount <= 0:
            fail(422, "Enter the renewal amount")
        rid = insert(
            db, expense_requests, claimant_id=u["id"], status="submitted",
            title=f"Renewal · {r['name']}"[:160],
            description=(f"{r['cadence'].title()} renewal due {r['renewal_date']}. {b.note}").strip()[:2000],
            amount=amount, expense_date=min(today(), r["renewal_date"]), category_id=r["category_id"],
            project_id=r["project_id"], subscription_id=i, supplier=r["vendor"] or r["name"],
            paid_by="company", receipt_note="Renewal invoice to follow from the vendor",
            created_at=now(), updated_at=now(), version=1,
        )
        request_log(db, u, rid, "submitted", "Created from subscription renewal")
        return {"id": rid}

    return write(request, b, run, seat_required=False)


@router.get("/subscriptions.csv")
def export_subscriptions(ctx=Depends(reader)):
    db, u = ctx
    found = subscription_rows(db)
    return csv_response(
        db, u, "masara-subscriptions.csv",
        ["Name", "Vendor", "Category", "Status", "Cadence", "Estimated cost per cycle (AED)", "Monthly estimate (AED)", "Next renewal", "Days left", "Auto-renew", "Owner", "Project", "Expensed to date (AED)"],
        [[r["name"], r["vendor"], r["category"], r["status"], r["cadence"], r["amount"], r["monthly_estimate"], r["renewal_date"], r["days_left"], "Yes" if r["auto_renew"] else "No", r["owner"], r["project"] or "", r["paid_total"]] for r in found],
        "finance.export.subscriptions",
    )


# ---------- overview ----------


def overview(db, u):
    t = today()
    start, _ = L.month_bounds(t)
    pl = L.profit_and_loss(db, start, t)
    ar = L.aging(db, "receivable", t)
    ap = L.aging(db, "payable", t)
    cash_accounts = [
        {"id": a["id"], "code": a["code"], "name": a["name"], "control": a["control"], "balance": a["balance"], "bank_name": a["bank_name"], "account_mask": a["account_mask"], "active": a["active"]}
        for a in L.account_balances(db, t)
        if a["control"] in L.CASH_CONTROLS
    ]
    adv = L.control_account(db, "advance")
    pre = L.control_account(db, "prepaid")
    bal = {a["id"]: a["balance"] for a in L.account_balances(db, t) if a["id"] in (adv["id"], pre["id"])}
    cf = L.cash_flow(db, start, t)
    active_subs = subscription_rows(db, subscriptions.c.status == "active")
    open_period = db.execute(select(periods).where(periods.c.status == "open").order_by(periods.c.start_date).limit(1)).mappings().first()
    recent = rows(db, event_select().order_by(events.c.posted_at.desc(), events.c.id.desc()).limit(8))
    return {
        "today": t.isoformat(),
        "period": t.strftime("%B %Y"),
        "month_start": start.isoformat(),
        "revenue": pl["total_income"],
        "expenses": pl["total_expenses"],
        "profit": pl["net_profit"],
        "cash_received": cf["operating"]["inflows"],
        "cash_paid": cf["operating"]["outflows"],
        "cash": s(sum((Decimal(a["balance"]) for a in cash_accounts), ZERO)),
        "cash_accounts": cash_accounts,
        "receivables": ar["total"],
        "receivables_overdue": s(sum((Decimal(v) for k, v in ar["buckets"].items() if k != "current"), ZERO)),
        "customer_credits": ar["unapplied_total"],
        "payables": ap["total"],
        "payables_overdue": s(sum((Decimal(v) for k, v in ap["buckets"].items() if k != "current"), ZERO)),
        "customer_advances": bal.get(adv["id"], "0.00"),
        "prepaid": bal.get(pre["id"], "0.00"),
        "recurring_estimate": s(sum((Decimal(r["monthly_estimate"]) for r in active_subs), ZERO)),
        "trend": L.monthly_trend(db, t, 6),
        "pending_requests": db.scalar(select(func.count()).select_from(expense_requests).where(expense_requests.c.status == "submitted")),
        "approved_unrecorded": db.scalar(select(func.count()).select_from(expense_requests).where(expense_requests.c.status == "approved")),
        "my_requests": db.scalar(select(func.count()).select_from(expense_requests).where(expense_requests.c.claimant_id == u["id"], expense_requests.c.status.in_(("draft", "returned", "submitted", "approved")))),
        "renewals": renewal_alerts(db),
        "open_period": out(open_period) if open_period else None,
        "last_closed": (L.last_closed(db) or None),
        "recent": recent,
        "breakdown": L.expense_breakdown(db, start, t)["rows"][:6],
        "has_postings": bool(db.scalar(select(entries.c.id).limit(1))),
        "can_write": u["canWriteFinance"],
    }


@router.get("/overview")
def overview_route(ctx=Depends(reader)):
    db, u = ctx
    return jsonable_encoder(overview(db, u))


@router.get("/alerts")
def alerts(ctx=Depends(reader)):
    """Bell items: renewal notices, approvals for the seat, the founder's returned requests."""
    db, u = ctx
    disclosed = transparency_summary(db)
    return {
        "renewals": renewal_alerts(db),
        "approvals": db.scalar(select(func.count()).select_from(expense_requests).where(expense_requests.c.status == "submitted")) if u["canWriteFinance"] else 0,
        "returned": db.scalar(select(func.count()).select_from(expense_requests).where(expense_requests.c.claimant_id == u["id"], expense_requests.c.status == "returned")),
        "transparency": disclosed["items"],
        "transparency_counts": disclosed["counts"],
        "transparency_total": disclosed["total"],
        "transparency_recent": disclosed["recent"],
    }


@router.get("/search")
def search(q_: str = Query(alias="q", min_length=1, max_length=120), ctx=Depends(reader)):
    db, u = ctx
    found = rows(
        db,
        select(events.c.id, events.c.number, events.c.kind, events.c.description, events.c.amount, events.c.effective_date)
        .where(or_(events.c.number.contains(q_, autoescape=True), events.c.description.contains(q_, autoescape=True), events.c.reference.contains(q_, autoescape=True)))
        .order_by(events.c.id.desc())
        .limit(8),
    )
    subs = rows(db, select(subscriptions.c.id, subscriptions.c.name, subscriptions.c.renewal_date).where(subscriptions.c.name.contains(q_, autoescape=True)).limit(5))
    reqs = rows(
        db,
        select(expense_requests.c.id, expense_requests.c.title, expense_requests.c.status, expense_requests.c.amount)
        .where(expense_requests.c.title.contains(q_, autoescape=True), or_(expense_requests.c.status != "draft", expense_requests.c.claimant_id == u["id"]))
        .limit(5),
    )
    return {"events": found, "subscriptions": subs, "requests": reqs}
