"""Phase 4 accounting gateway, open items and financial report arithmetic.

Every financial write runs inside ``finance.write``: one READ COMMITTED
transaction that has already locked the singleton ``finance_lock`` row and
re-checked the finance seat. That serializes all postings, allocations,
reconciliations and period closes in a single stable lock order.

``post`` is the only way to record a journal. It inserts the event header,
stages lines and calls the database routine ``post_entry``, which validates
the open period and exact balance and is the sole writer of journal rows.
Amounts are ``Decimal`` rounded half-up to fils; JSON carries decimal strings.

Phase 5 integration: invoices, credit notes and refunds will call ``post``
with ``source=("invoice", id)`` and settle items with ``settle``. The
``SOURCE_KINDS`` set lists the kinds reserved for that phase.
"""

import calendar
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from sqlalchemy import and_, case, func, literal, or_, select, text, union_all
from sqlalchemy.exc import DBAPIError
from migrations.runtime_v6 import (
    accounts,
    categories,
    clients,
    counterparties,
    entries,
    events,
    expense_requests,
    lines,
    number_series,
    periods,
    posting_lines,
    prepaid,
    projects,
    settlements,
)
from .crm import fail, insert, now, today

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
PARTY_CONTROLS = ("receivable", "payable", "advance")
CASH_CONTROLS = ("cash", "bank")
# Manual journals may not touch these: they need their own source documents and
# open items. Cash and bank are allowed (equipment purchases, capital) and their
# cash-flow class is derived from the counterpart accounts.
PROTECTED_CONTROLS = ("receivable", "payable", "advance", "tax", "prepaid")
KINDS = (
    "income",
    "expense",
    "receipt",
    "payment",
    "transfer",
    "journal",
    "opening",
    "recognition",
    "prepaid_recognition",
    "reversal",
)
# Reserved for Phase 5 (quotations, invoices and payments). Not accepted yet.
SOURCE_KINDS = ("invoice", "credit_note", "refund", "customer_receipt")
CADENCE_MONTHS = {"monthly": 1, "quarterly": 3, "semiannual": 6, "annual": 12}


def q(value) -> Decimal:
    return Decimal(value or 0).quantize(CENT, ROUND_HALF_UP)


def s(value) -> str:
    return format(q(value), ".2f")


@dataclass
class Line:
    account_id: int
    debit: Decimal = ZERO
    credit: Decimal = ZERO
    counterparty_id: int | None = None
    project_id: int | None = None
    category_id: int | None = None
    due_date: date | None = None
    memo: str = ""
    cash_flow: str | None = None
    extra: dict = field(default_factory=dict)


# ---------- master data ----------


def account(db, i):
    row = db.execute(select(accounts).where(accounts.c.id == i)).mappings().first()
    if row is None:
        fail(422, "Unknown account")
    return dict(row)


def control_account(db, control):
    row = (
        db.execute(
            select(accounts)
            .where(accounts.c.control == control, accounts.c.system == True)
            .order_by(accounts.c.code)
        )
        .mappings()
        .first()
    )
    if row is None:
        fail(409, f"No {control} control account is configured")
    return dict(row)


def by_code(db, code):
    row = db.execute(select(accounts).where(accounts.c.code == code)).mappings().first()
    if row is None:
        fail(409, f"Account {code} is not configured")
    return dict(row)


def cash_account(db, i):
    a = account(db, i)
    if a["control"] not in CASH_CONTROLS or not a["active"]:
        fail(422, "Choose an active cash or bank account")
    return a


def category(db, i):
    row = db.execute(select(categories).where(categories.c.id == i)).mappings().first()
    if row is None:
        fail(422, "Unknown expense category")
    return dict(row)


def counterparty(db, i, *kinds):
    row = db.execute(select(counterparties).where(counterparties.c.id == i)).mappings().first()
    if row is None or (kinds and row["kind"] not in kinds):
        fail(422, "Choose a valid " + " or ".join(kinds or ("counterparty",)))
    return dict(row)


def unique_name(db, kind, name):
    base, n = name.strip()[:170] or "Unnamed", 1
    candidate = base
    while db.scalar(
        select(counterparties.c.id).where(counterparties.c.kind == kind, counterparties.c.name == candidate)
    ):
        n += 1
        candidate = f"{base} ({n})"
    return candidate


def customer_for_client(db, client_id):
    found = db.scalar(select(counterparties.c.id).where(counterparties.c.client_id == client_id))
    if found:
        return found
    client = db.execute(select(clients.c.id, clients.c.name, clients.c.email).where(clients.c.id == client_id)).first()
    if client is None:
        fail(422, "Unknown client")
    return insert(
        db,
        counterparties,
        kind="customer",
        name=unique_name(db, "customer", client.name),
        client_id=client.id,
        email=client.email or "",
        created_at=now(),
    )


def supplier_named(db, name):
    name = name.strip()
    if not name:
        fail(422, "Enter the supplier")
    found = db.scalar(
        select(counterparties.c.id).where(counterparties.c.kind == "supplier", counterparties.c.name == name)
    )
    return found or insert(db, counterparties, kind="supplier", name=name[:180], created_at=now())


def claimant_for(db, user_id, name):
    found = db.scalar(select(counterparties.c.id).where(counterparties.c.user_id == user_id))
    return found or insert(
        db, counterparties, kind="claimant", name=unique_name(db, "claimant", name), user_id=user_id, created_at=now()
    )


def check_project_party(db, project_id, client_id, lead_id=None):
    """A project may only be billed to its own client (or, before conversion, its own lead)."""
    if not project_id:
        return
    pr = db.execute(select(projects.c.client_id, projects.c.lead_id).where(projects.c.id == project_id).with_for_update()).first()
    if pr is None:
        fail(422, "Unknown project")
    if client_id and pr.client_id and pr.client_id != client_id:
        fail(422, "The project belongs to a different client")
    if not client_id and lead_id and pr.lead_id and pr.lead_id != lead_id:
        fail(422, "The project belongs to a different lead")


def resolve_customer(db, client_id, counterparty_id):
    if not counterparty_id and client_id:
        counterparty_id = customer_for_client(db, client_id)
    if counterparty_id:
        party = counterparty(db, counterparty_id, "customer")
        if client_id and party["client_id"] != client_id:
            fail(422, "The customer account belongs to a different client")
        return party
    return None


def project_ok(db, project_id):
    if project_id and not db.scalar(select(projects.c.id).where(projects.c.id == project_id)):
        fail(422, "Unknown project")
    return project_id


# ---------- periods and numbering ----------


def month_bounds(d: date):
    start = d.replace(day=1)
    return start, d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int, day: int | None = None):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(day or d.day, calendar.monthrange(y, m)[1]))


def last_closed(db):
    return db.scalar(select(func.max(periods.c.end_date)).where(periods.c.status == "closed"))


def ensure_period(db, d: date):
    """Find or create the open month for ``d``, keeping months contiguous."""
    closed = last_closed(db)
    if closed and d <= closed:
        fail(409, f"The period containing {d.isoformat()} is closed. Use a date after {closed.isoformat()}.")
    row = (
        db.execute(select(periods).where(periods.c.start_date <= d, periods.c.end_date >= d))
        .mappings()
        .first()
    )
    if row:
        return dict(row)
    first = db.scalar(select(func.min(periods.c.start_date)))
    last = db.scalar(select(func.max(periods.c.end_date)))
    start, _ = month_bounds(d)
    if first is None:
        cursor, stop = start, start
    elif start < first:
        cursor, stop = start, add_months(first, -1, 1)
    else:
        cursor, stop = last + timedelta(days=1), start
    while cursor <= stop:
        a, b = month_bounds(cursor)
        insert(db, periods, start_date=a, end_date=b, status="open")
        cursor = b + timedelta(days=1)
    return dict(
        db.execute(select(periods).where(periods.c.start_date <= d, periods.c.end_date >= d)).mappings().one()
    )


def next_number(db):
    n = db.scalar(select(number_series.c.next).where(number_series.c.series == "FIN").with_for_update())
    db.execute(number_series.update().where(number_series.c.series == "FIN").values(next=n + 1))
    return f"FN-{n:06d}"


AUTO_KEYED = ("income", "expense", "receipt", "payment", "transfer")


def auto_key(kind, rows, counterparty_id, cash_account_id, d):
    """Fingerprint of a reference-less cash or credit event: same kind, party, account, amount and day."""
    amount = s(sum((l.debit for l in rows), ZERO))
    accounts_ = ",".join(sorted(str(l.account_id) for l in rows))
    return f"auto|{kind}|{counterparty_id or '-'}|{cash_account_id or accounts_}|{amount}|{d.isoformat()}"


def dedupe(db, base):
    """Business uniqueness that survives a reversal: a reversed record frees its reference."""
    if not base:
        return None
    base = base.lower()[:180]
    found = db.execute(
        select(events.c.id, events.c.number).where(events.c.dedupe_key.startswith(base + "|", autoescape=True))
    ).all()
    if found:
        reversed_ids = set(
            db.scalars(select(events.c.reverses).where(events.c.reverses.in_([r.id for r in found])))
        )
        live = [r for r in found if r.id not in reversed_ids]
        if live:
            if base.startswith("auto|"):
                fail(409, f"An identical transaction (same party, account, amount and date) was already recorded as {live[0].number}. "
                          "If this is a separate transaction, enter its bank or voucher reference.")
            fail(409, f"This reference was already recorded as {live[0].number}")
    return f"{base}|{len(found)}"


# ---------- posting gateway ----------


def assign_cash_flow(kind, rows, accts):
    cash = [l for l in rows if accts[l.account_id]["control"] in CASH_CONTROLS]
    if not cash or all(l.cash_flow for l in cash):
        return
    if kind == "transfer":
        cls = "internal"
    elif kind == "opening":
        cls = "opening"
    else:
        classes = {
            accts[l.account_id]["cash_flow"] for l in rows if accts[l.account_id]["control"] not in CASH_CONTROLS
        }
        if len(classes) > 1:
            fail(
                422,
                "Split cash movements with different cash-flow classes (operating, investing, financing) into separate transactions",
            )
        cls = classes.pop() if classes else "internal"
    for l in cash:
        l.cash_flow = l.cash_flow or cls


def check_lines(db, kind, rows):
    if len(rows) < 2:
        fail(422, "A journal needs at least two lines")
    accts = {}
    for l in rows:
        l.debit, l.credit = q(l.debit), q(l.credit)
        if (l.debit > 0) == (l.credit > 0) or l.debit < 0 or l.credit < 0:
            fail(422, "Each line needs exactly one positive debit or credit")
        a = accts.get(l.account_id) or account(db, l.account_id)
        accts[l.account_id] = a
        if not a["active"] or not a["postable"]:
            fail(422, f"Account {a['code']} {a['name']} is not active for posting")
        if a["control"] in PARTY_CONTROLS and not l.counterparty_id:
            fail(422, f"Account {a['code']} {a['name']} needs a customer or supplier on each line")
        if l.counterparty_id:
            cp = counterparty(db, l.counterparty_id)
            if a["control"] in ("receivable", "advance") and cp["kind"] != "customer":
                fail(422, f"Account {a['code']} accepts customers only")
            if a["control"] == "payable" and cp["kind"] not in ("supplier", "claimant"):
                fail(422, f"Account {a['code']} accepts suppliers or claimants only")
        if l.project_id and l.counterparty_id and cp["kind"] == "customer" and kind != "reversal":
            check_project_party(db, l.project_id, cp["client_id"])
        else:
            project_ok(db, l.project_id)
    debit, credit = sum(l.debit for l in rows), sum(l.credit for l in rows)
    if debit != credit:
        fail(422, f"Debits (AED {s(debit)}) must equal credits (AED {s(credit)})")
    assign_cash_flow(kind, rows, accts)
    return debit


def readiness_gate(db, kind, d: date):
    from .config import PRODUCTION
    from .readiness import posting

    if PRODUCTION:
        posting(db, kind, d)


def norm_ref(value):
    return " ".join((value or "").split()).lower()[:80]


CASH_EXEMPT = ("transfer", "reversal", "opening")


def claimant_capacity(db, account_id, party_id, day):
    """Lowest payable balance from day forward, including subsequent dated corrections."""
    movement = func.sum(lines.c.credit - lines.c.debit)
    history = db.execute(
        select(entries.c.effective_date, movement)
        .join(lines, lines.c.entry_id == entries.c.id)
        .where(lines.c.account_id == account_id, lines.c.counterparty_id == party_id)
        .group_by(entries.c.effective_date).order_by(entries.c.effective_date)
    ).all()
    balance = sum((amount for when, amount in history if when <= day), ZERO)
    available = balance
    for when, amount in history:
        if when > day:
            balance += amount
            available = min(available, balance)
    return available


def check_claimant_payables(db, rows, day):
    payable = control_account(db, "payable")["id"]
    reductions = {}
    for row in rows:
        if row.account_id == payable and row.counterparty_id:
            party = row.counterparty_id
            reductions[party] = reductions.get(party, ZERO) + row.debit - row.credit
    for party, amount in reductions.items():
        if amount > 0 and counterparty(db, party)["kind"] == "claimant":
            available = claimant_capacity(db, payable, party, day)
            if amount > available:
                fail(422, f"The amount exceeds what is owed (AED {s(available)})")


def cash_duplicate(db, kind, rows, d: date, counterparty_id, bank_ref):
    """One bank movement is recorded once, whichever route records it.

    A cash line matches a live (unreversed) cash movement on the same account, side, amount and
    date when both carry the same bank reference, or when a reference is missing and both are for
    the same customer or supplier. Transfers, openings and reversals are not movements to match."""
    if kind in CASH_EXEMPT:
        return
    from migrations.runtime_v7 import payments

    for l in rows:
        a = account(db, l.account_id)
        if a["control"] not in CASH_CONTROLS:
            continue
        side = lines.c.debit if l.debit > 0 else lines.c.credit
        amount = l.debit if l.debit > 0 else l.credit
        reversed_ids = select(events.c.reverses).where(events.c.reverses.is_not(None), events.c.effective_date <= d)
        found = db.execute(
            select(events.c.number, events.c.reference, events.c.bank_reference,
                   func.coalesce(lines.c.counterparty_id, events.c.counterparty_id).label("party"),
                   payments.c.reference.label("pay_ref"), payments.c.id.label("pay_id"))
            .select_from(lines)
            .join(entries, entries.c.id == lines.c.entry_id)
            .join(events, events.c.id == entries.c.event_id)
            .outerjoin(payments, payments.c.event_id == events.c.id)
            .where(lines.c.account_id == l.account_id, side == amount, entries.c.effective_date == d,
                   events.c.kind.notin_(CASH_EXEMPT), events.c.id.notin_(reversed_ids))
        ).mappings().all()
        for f in found:
            other = f["bank_reference"] if f["bank_reference"] is not None else norm_ref(f["pay_ref"] if f["pay_id"] else f["reference"])
            if (bank_ref and other == bank_ref) or ((not bank_ref or not other) and f["party"] == (l.counterparty_id or counterparty_id)):
                fail(409, f"This bank movement (AED {s(amount)} on {d.isoformat()}"
                          + (f", reference {bank_ref}" if bank_ref else "") + f") is already recorded as {f['number']}. "
                          "Record it once; if it is a separate movement, enter its own bank reference.")


def gateway_error(err: DBAPIError):
    code = getattr(err.orig, "args", [None])[0]
    message = str(getattr(err.orig, "args", ["", ""])[1]) if code else ""
    if code == 1644:
        if "signed-in finance founder" in message:
            fail(403, message)
        invalid = message.startswith(("A journal needs", "Each line", "Unknown"))
        fail(422 if invalid else 409, message)
    if code == 1062:
        fail(409, "This transaction was already recorded")
    raise err


def post(
    db,
    u,
    kind,
    d: date,
    rows: list[Line],
    *,
    description="",
    reference="",
    dedupe_base=None,
    counterparty_id=None,
    project_id=None,
    cash_account_id=None,
    category_id=None,
    amount=None,
    treatment="",
    due_date=None,
    reverses=None,
    request_id=None,
    subscription_id=None,
    source=None,
    payload=None,
    bank_reference=None,
):
    if kind not in KINDS:
        fail(422, "Unsupported financial event")
    if d > today():
        fail(422, "Future-dated postings are not allowed")
    if source and source[0] not in SOURCE_KINDS:
        fail(422, "Unsupported source document")
    readiness_gate(db, "opening_reversal" if kind == "reversal" and treatment == "opening" else kind, d)
    ensure_period(db, d)
    total = check_lines(db, kind, rows)
    check_claimant_payables(db, rows, d)
    if kind == "opening" and any(l.debit > 0 and account(db, l.account_id)["control"] == "advance" for l in rows):
        fail(422, "Opening customer advances are credits. Record the advance itself, not its use")
    bank_ref = norm_ref(reference if bank_reference is None else bank_reference)
    cash_duplicate(db, kind, rows, d, counterparty_id, bank_ref)
    if not dedupe_base and kind in AUTO_KEYED and not reverses:
        dedupe_base = auto_key(kind, rows, counterparty_id, cash_account_id, d)
    key = dedupe(db, dedupe_base)
    number = next_number(db)
    event_id = insert(
        db,
        events,
        number=number,
        kind=kind,
        effective_date=d,
        description=description[:500],
        reference=reference[:80],
        dedupe_key=key,
        counterparty_id=counterparty_id,
        project_id=project_id,
        cash_account_id=cash_account_id,
        category_id=category_id,
        amount=q(amount if amount is not None else total),
        treatment=treatment,
        due_date=due_date,
        reverses=reverses,
        request_id=request_id,
        subscription_id=subscription_id,
        bank_reference=bank_ref,
        source_type=source[0] if source else None,
        source_id=source[1] if source else None,
        prepared_by=u["id"],
        posted_at=now(),
        payload=payload,
    )
    batch = str(uuid.uuid4())
    db.execute(
        posting_lines.insert(),
        [
            dict(
                batch=batch,
                line_no=n,
                account_id=l.account_id,
                debit=l.debit,
                credit=l.credit,
                counterparty_id=l.counterparty_id,
                project_id=l.project_id,
                category_id=l.category_id,
                due_date=l.due_date,
                cash_flow=l.cash_flow,
                memo=(l.memo or "")[:300],
            )
            for n, l in enumerate(rows, 1)
        ],
    )
    try:
        entry_id = db.execute(text("CALL post_entry(:b, :e)"), {"b": batch, "e": event_id}).scalar()
    except DBAPIError as err:
        gateway_error(err)
    return {"id": event_id, "number": number, "entry_id": entry_id, "amount": s(total)}


def entry_lines(db, event_id):
    return [
        dict(r)
        for r in db.execute(
            select(lines, accounts.c.control, accounts.c.code)
            .join(entries, entries.c.id == lines.c.entry_id)
            .join(accounts, accounts.c.id == lines.c.account_id)
            .where(entries.c.event_id == event_id)
            .order_by(lines.c.line_no)
        ).mappings()
    ]


# ---------- open items and settlement ----------


def applied_subquery(as_of=None):
    effect = case((settlements.c.reverses.is_(None), settlements.c.amount), else_=-settlements.c.amount)
    cut = [settlements.c.effective_date <= as_of] if as_of else []
    both = union_all(
        select(settlements.c.debit_line.label("line_id"), effect.label("effect")).where(*cut),
        select(settlements.c.credit_line.label("line_id"), effect.label("effect")).where(*cut),
    ).subquery()
    return (
        select(both.c.line_id, func.sum(both.c.effect).label("applied")).group_by(both.c.line_id).subquery()
    )


def residual(db, line_id, as_of=None):
    l = db.execute(select(lines.c.debit, lines.c.credit).where(lines.c.id == line_id)).first()
    a = applied_subquery(as_of)
    applied = db.scalar(select(a.c.applied).where(a.c.line_id == line_id)) or ZERO
    return q(l.debit + l.credit - applied)


def active_settlements(db, line_id):
    compensated = select(settlements.c.reverses).where(settlements.c.reverses.isnot(None))
    return [
        dict(r)
        for r in db.execute(
            select(settlements).where(
                or_(settlements.c.debit_line == line_id, settlements.c.credit_line == line_id),
                settlements.c.reverses.is_(None),
                settlements.c.id.notin_(compensated),
            )
        ).mappings()
    ]


def line_with_entry(db, line_id):
    row = (
        db.execute(
            select(lines, entries.c.effective_date, entries.c.event_id, accounts.c.control)
            .join(entries, entries.c.id == lines.c.entry_id)
            .join(accounts, accounts.c.id == lines.c.account_id)
            .where(lines.c.id == line_id)
        )
        .mappings()
        .first()
    )
    if row is None:
        fail(422, "Unknown open item")
    return dict(row)


def settle(db, u, debit_line, credit_line, amount, d: date, event_id=None):
    amount = q(amount)
    if amount <= 0:
        fail(422, "Allocation amounts must be positive")
    dl, cl = line_with_entry(db, debit_line), line_with_entry(db, credit_line)
    if dl["debit"] <= 0 or cl["credit"] <= 0:
        fail(422, "Allocate a debit item against a credit item")
    if dl["account_id"] != cl["account_id"] or dl["control"] not in PARTY_CONTROLS:
        fail(422, "Both items must be on the same receivable, payable or advance account")
    if dl["counterparty_id"] != cl["counterparty_id"]:
        fail(422, "Both items must belong to the same customer or supplier")
    if d < max(dl["effective_date"], cl["effective_date"]):
        fail(422, "An allocation cannot be dated before either item")
    if d > today():
        fail(422, "Future-dated allocations are not allowed")
    ensure_period(db, d)
    for item in (dl, cl):
        left = capacity(db, item["id"], d)
        if amount > left:
            fail(409, f"Only AED {s(left)} remains open on that item")
    return insert(
        db,
        settlements,
        debit_line=debit_line,
        credit_line=credit_line,
        amount=amount,
        effective_date=d,
        event_id=event_id,
        actor=u["id"],
        created_at=now(),
    )


def capacity(db, line_id, d: date):
    """Open amount available to a new allocation dated ``d``: the smallest residual at ``d`` and at
    every later allocation date, so a backdated allocation never over-settles an intervening date."""
    later = set(
        db.scalars(
            select(settlements.c.effective_date).where(
                or_(settlements.c.debit_line == line_id, settlements.c.credit_line == line_id),
                settlements.c.effective_date > d,
            )
        )
    )
    return min([residual(db, line_id, d), residual(db, line_id)] + [residual(db, line_id, x) for x in later])


def compensate(db, u, settlement, d: date, event_id=None):
    if d < settlement["effective_date"]:
        fail(422, "A compensating allocation cannot predate the original")
    if d > today():
        fail(422, "Future-dated allocations are not allowed")
    ensure_period(db, d)
    return insert(
        db,
        settlements,
        debit_line=settlement["debit_line"],
        credit_line=settlement["credit_line"],
        amount=settlement["amount"],
        effective_date=d,
        event_id=event_id,
        reverses=settlement["id"],
        actor=u["id"],
        created_at=now(),
    )


def open_items(db, control, counterparty_id=None, include_zero=False, as_of=None):
    a = applied_subquery(as_of)
    remaining = (lines.c.debit + lines.c.credit - func.coalesce(a.c.applied, 0)).label("residual")
    stmt = (
        select(
            lines.c.id,
            lines.c.debit,
            lines.c.credit,
            lines.c.due_date,
            lines.c.counterparty_id,
            lines.c.project_id,
            lines.c.memo,
            accounts.c.code.label("account_code"),
            entries.c.effective_date,
            events.c.id.label("event_id"),
            events.c.number,
            events.c.kind,
            events.c.description,
            events.c.reference,
            counterparties.c.name.label("counterparty"),
            remaining,
        )
        .join(entries, entries.c.id == lines.c.entry_id)
        .join(events, events.c.id == entries.c.event_id)
        .join(accounts, accounts.c.id == lines.c.account_id)
        .join(counterparties, counterparties.c.id == lines.c.counterparty_id)
        .outerjoin(a, a.c.line_id == lines.c.id)
        .where(accounts.c.control == control)
        .order_by(lines.c.due_date, entries.c.effective_date, lines.c.id)
    )
    if counterparty_id:
        stmt = stmt.where(lines.c.counterparty_id == counterparty_id)
    if as_of:
        stmt = stmt.where(entries.c.effective_date <= as_of)
    if not include_zero:
        stmt = stmt.where(remaining != 0)
    out = []
    for r in db.execute(stmt).mappings():
        r = dict(r)
        r["side"] = "debit" if r["debit"] > 0 else "credit"
        r["original"] = s(r["debit"] + r["credit"])
        r["residual"] = s(r["residual"])
        for k in ("debit", "credit"):
            r.pop(k)
        out.append(r)
    return out


def aging(db, control, as_of: date):
    """Outstanding items by due-date bucket; unapplied items are reported separately."""
    owed_side = "debit" if control == "receivable" else "credit"
    buckets = ["current", "1-30", "31-60", "61-90", "91+"]
    totals = {b: ZERO for b in buckets}
    items, unapplied = [], []
    for item in open_items(db, control, as_of=as_of):
        amount = Decimal(item["residual"])
        if item["side"] != owed_side:
            unapplied.append(item)
            continue
        due = item["due_date"] or item["effective_date"]
        late = (as_of - due).days
        b = "current" if late <= 0 else "1-30" if late <= 30 else "31-60" if late <= 60 else "61-90" if late <= 90 else "91+"
        item["bucket"], item["days_overdue"] = b, max(late, 0)
        totals[b] += amount
        items.append(item)
    return {
        "as_of": as_of.isoformat(),
        "control": control,
        "items": items,
        "unapplied": unapplied,
        "buckets": {b: s(v) for b, v in totals.items()},
        "total": s(sum(totals.values(), ZERO)),
        "unapplied_total": s(sum((Decimal(i["residual"]) for i in unapplied), ZERO)),
    }


def advance_balance(db, counterparty_id, as_of=None):
    adv = control_account(db, "advance")
    stmt = (
        select(func.coalesce(func.sum(lines.c.credit - lines.c.debit), 0))
        .join(entries, entries.c.id == lines.c.entry_id)
        .where(lines.c.account_id == adv["id"], lines.c.counterparty_id == counterparty_id)
    )
    if as_of:
        stmt = stmt.where(entries.c.effective_date <= as_of)
    return q(db.scalar(stmt))


def advance_sources(db, counterparty_id, d: date, only_events=None, exclude_events=()):
    """Advance credit items (money held for the customer) open at ``d``, oldest first, with capacity."""
    adv = control_account(db, "advance")
    stmt = (
        select(lines.c.id)
        .join(entries, entries.c.id == lines.c.entry_id)
        .where(lines.c.account_id == adv["id"], lines.c.counterparty_id == counterparty_id, lines.c.credit > 0,
               entries.c.effective_date <= d)
        .order_by(entries.c.effective_date, lines.c.id)
    )
    if only_events is not None:
        if not only_events:
            return []
        stmt = stmt.where(entries.c.event_id.in_(list(only_events)))
    if exclude_events:
        stmt = stmt.where(entries.c.event_id.notin_(list(exclude_events)))
    out = []
    for line_id in db.scalars(stmt):
        cap = capacity(db, line_id, d)
        if cap > 0:
            out.append((line_id, cap))
    return out


def consume_advance(db, u, event_id, sources, d: date):
    """Allocate the event's advance debit (application, credit or recognition) to specific advances."""
    debit = next((l for l in entry_lines(db, event_id) if l["control"] == "advance" and l["debit"] > 0), None)
    if debit is None:
        return
    need = q(debit["debit"])
    for line_id, cap in sources:
        take = min(cap, need)
        if take > 0:
            settle(db, u, debit["id"], line_id, take, d, event_id)
            need -= take
    if need > 0:
        fail(409, f"Only AED {s(q(debit['debit']) - need)} of the customer's advance is available on {d.isoformat()}")


# ---------- reversal ----------


def reverse(db, u, event_id, d: date, reason: str):
    ev = db.execute(select(events).where(events.c.id == event_id)).mappings().first()
    if ev is None:
        fail(404, "Record not found")
    if ev["kind"] == "reversal":
        fail(409, "A reversal cannot itself be reversed. Record a new transaction instead.")
    if db.scalar(select(events.c.number).where(events.c.reverses == event_id)):
        fail(409, f"{ev['number']} has already been reversed")
    if d < ev["effective_date"]:
        fail(422, "A reversal cannot be dated before the original transaction")
    original = entry_lines(db, event_id)
    compensations = []
    for l in original:
        if l["control"] not in PARTY_CONTROLS:
            continue
        active = active_settlements(db, l["id"])
        if not active:
            continue
        if l["control"] == "advance" and l["credit"] > 0:
            fail(409, f"Part of the advance in {ev['number']} was applied, credited or recognized. Reverse those first.")
        if l["control"] == "advance" or ev["kind"] in ("receipt", "payment"):
            compensations += active
        else:
            fail(409, f"Reverse the receipts or payments allocated to {ev['number']} first")
    if ev["kind"] == "expense" and db.scalar(select(prepaid.c.id).where(prepaid.c.event_id == event_id)):
        sid = db.scalar(select(prepaid.c.id).where(prepaid.c.event_id == event_id))
        if recognized_months(db, sid):
            fail(409, "Reverse this prepaid expense's monthly recognitions first")
    mirrored = [
        Line(
            account_id=l["account_id"],
            debit=l["credit"],
            credit=l["debit"],
            counterparty_id=l["counterparty_id"],
            project_id=l["project_id"],
            category_id=l["category_id"],
            due_date=l["due_date"],
            memo="Reversal: " + (l["memo"] or ""),
            cash_flow=l["cash_flow"],
        )
        for l in original
    ]
    result = post(
        db,
        u,
        "reversal",
        d,
        mirrored,
        description=f"Reversal of {ev['number']}: {reason}",
        reference=ev["reference"],
        counterparty_id=ev["counterparty_id"],
        project_id=ev["project_id"],
        cash_account_id=ev["cash_account_id"],
        category_id=ev["category_id"],
        amount=ev["amount"],
        treatment=ev["kind"],
        reverses=event_id,
        request_id=ev["request_id"],
        subscription_id=ev["subscription_id"],
        payload={"reason": reason, "reverses": ev["number"]},
    )
    for settlement in compensations:
        compensate(db, u, settlement, d, result["id"])
    new = entry_lines(db, result["id"])
    for old, mirror in zip(original, new):
        if old["control"] in PARTY_CONTROLS:
            debit, credit = (old, mirror) if old["debit"] > 0 else (mirror, old)
            settle(db, u, debit["id"], credit["id"], old["debit"] + old["credit"], d, result["id"])
    if ev["request_id"]:
        db.execute(
            expense_requests.update()
            .where(expense_requests.c.id == ev["request_id"], expense_requests.c.event_id == event_id)
            .values(status="approved", event_id=None, updated_at=now(), version=expense_requests.c.version + 1)
        )
    result["reverses"] = ev["number"]
    return result


# ---------- prepaid expenses ----------


def schedule_amounts(total: Decimal, months: int):
    per = q(total / months)
    return [per] * (months - 1) + [q(total - per * (months - 1))]


def recognized_months(db, schedule_id):
    """Months recognized by a recognition event that has not been reversed."""
    reversed_ids = select(events.c.reverses).where(events.c.reverses.isnot(None))
    found = db.execute(
        select(events.c.payload).where(
            events.c.kind == "prepaid_recognition",
            events.c.dedupe_key.startswith(f"prepaid|{schedule_id}|", autoescape=True),
            events.c.id.notin_(reversed_ids),
        )
    ).scalars()
    return {p["month"] for p in found if p}


def unrecognized_prepaid(db, through: date):
    """Schedules with months starting on or before ``through`` that are not yet recognized."""
    reversed_ids = set(db.scalars(select(events.c.reverses).where(events.c.reverses.isnot(None))))
    found = []
    for sch in db.execute(select(prepaid)).mappings():
        if sch["event_id"] in reversed_ids:
            continue
        status = prepaid_status(db, dict(sch))
        due = [m["month"] for m in status["months"] if not m["recognized"] and date.fromisoformat(m["month"] + "-01") <= through]
        if due:
            found.append({"schedule": sch["id"], "months": due})
    return found


def prepaid_status(db, sch):
    total = q(sch["total"])
    amounts = schedule_amounts(total, sch["months"])
    done = recognized_months(db, sch["id"])
    t = today()
    months = []
    for i, amount in enumerate(amounts):
        start = add_months(sch["start_month"], i, 1)
        key = start.strftime("%Y-%m")
        months.append({"month": key, "amount": s(amount), "recognized": key in done, "due": start <= t})
    recognized = sum((Decimal(m["amount"]) for m in months if m["recognized"]), ZERO)
    return {
        "months": months,
        "recognized": s(recognized),
        "remaining": s(total - recognized),
        "due_now": sum(1 for m in months if m["due"] and not m["recognized"]),
    }


def recognize_prepaid(db, u, schedule_id, through: date):
    sch = db.execute(select(prepaid).where(prepaid.c.id == schedule_id)).mappings().first()
    if sch is None:
        fail(404, "Record not found")
    ev = db.execute(select(events).where(events.c.id == sch["event_id"])).mappings().one()
    if db.scalar(select(events.c.id).where(events.c.reverses == ev["id"])):
        fail(409, "This prepaid expense was reversed")
    through = min(through, today())
    pre = control_account(db, "prepaid")
    posted = []
    status = prepaid_status(db, sch)
    for m in status["months"]:
        start = date.fromisoformat(m["month"] + "-01")
        if m["recognized"] or start > through:
            continue
        d = max(min(month_bounds(start)[1], today()), ev["effective_date"])
        closed = last_closed(db)
        if closed and d <= closed:
            d = closed + timedelta(days=1)  # catch-up for a month that closed unrecognized
        posted.append(
            post(
                db,
                u,
                "prepaid_recognition",
                d,
                [
                    Line(sch["account_id"], debit=Decimal(m["amount"]), project_id=sch["project_id"], category_id=sch["category_id"], memo=f"Prepaid {m['month']}"),
                    Line(pre["id"], credit=Decimal(m["amount"]), project_id=sch["project_id"], memo=f"Prepaid {m['month']}"),
                ],
                description=(f"Recognize {m['month']} of {ev['number']} {ev['description']}" + (" (catch-up after close)" if d > month_bounds(start)[1] else ""))[:500],
                dedupe_base=f"prepaid|{sch['id']}|{m['month']}",
                project_id=sch["project_id"],
                category_id=sch["category_id"],
                payload={"schedule": sch["id"], "month": m["month"], "source": ev["number"]},
            )
        )
    if not posted:
        fail(409, "No months are due for recognition")
    return {"posted": posted}


# ---------- reports ----------


def movement(db, start=None, end=None, *cond, by=(lines.c.account_id,)):
    stmt = (
        select(*by, func.coalesce(func.sum(lines.c.debit), 0), func.coalesce(func.sum(lines.c.credit), 0))
        .join(entries, entries.c.id == lines.c.entry_id)
        .where(*cond)
        .group_by(*by)
    )
    if start:
        stmt = stmt.where(entries.c.effective_date >= start)
    if end:
        stmt = stmt.where(entries.c.effective_date <= end)
    return {tuple(r[: len(by)]) if len(by) > 1 else r[0]: (q(r[-2]), q(r[-1])) for r in db.execute(stmt)}


def chart(db):
    return [dict(r) for r in db.execute(select(accounts).order_by(accounts.c.code)).mappings()]


def normal_balance(kind, debit, credit):
    return debit - credit if kind in ("asset", "expense") else credit - debit


def trial_balance(db, start: date, end: date):
    opening = movement(db, None, start - timedelta(days=1))
    period = movement(db, start, end)
    out, totals = [], {k: ZERO for k in ("opening_debit", "opening_credit", "debit", "credit", "closing_debit", "closing_credit")}
    for a in chart(db):
        od, oc = opening.get(a["id"], (ZERO, ZERO))
        md, mc = period.get(a["id"], (ZERO, ZERO))
        if not any((od, oc, md, mc)):
            continue
        on, cn = od - oc, od - oc + md - mc
        row = {
            "account_id": a["id"],
            "code": a["code"],
            "name": a["name"],
            "kind": a["kind"],
            "opening_debit": max(on, ZERO),
            "opening_credit": max(-on, ZERO),
            "debit": md,
            "credit": mc,
            "closing_debit": max(cn, ZERO),
            "closing_credit": max(-cn, ZERO),
        }
        for k in totals:
            totals[k] += row[k]
        out.append({k: s(v) if isinstance(v, Decimal) else v for k, v in row.items()})
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": out,
        "totals": {k: s(v) for k, v in totals.items()},
        "balanced": totals["debit"] == totals["credit"] and totals["closing_debit"] == totals["closing_credit"],
    }


def profit_and_loss(db, start: date, end: date, project_id=None):
    cond = [lines.c.project_id == project_id] if project_id else []
    moved = movement(db, start, end, *cond)
    sections = {"income": [], "direct": [], "operating": []}
    totals = {k: ZERO for k in sections}
    for a in chart(db):
        if a["kind"] not in ("income", "expense") or a["id"] not in moved:
            continue
        d, c = moved[a["id"]]
        value = normal_balance(a["kind"], d, c)
        key = "income" if a["kind"] == "income" else "direct" if a["code"].startswith("5") else "operating"
        sections[key].append({"account_id": a["id"], "code": a["code"], "name": a["name"], "amount": s(value)})
        totals[key] += value
    expenses = totals["direct"] + totals["operating"]
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "project_id": project_id,
        "income": sections["income"],
        "direct_costs": sections["direct"],
        "operating_expenses": sections["operating"],
        "total_income": s(totals["income"]),
        "total_direct_costs": s(totals["direct"]),
        "gross_profit": s(totals["income"] - totals["direct"]),
        "total_operating_expenses": s(totals["operating"]),
        "total_expenses": s(expenses),
        "net_profit": s(totals["income"] - expenses),
    }


def earnings(db, start, end):
    moved = movement(db, start, end)
    total = ZERO
    for a in chart(db):
        if a["kind"] in ("income", "expense") and a["id"] in moved:
            d, c = moved[a["id"]]
            total += c - d
    return total


def balance_sheet(db, as_of: date):
    """Fiscal year = calendar year (pending D3). Prior-year profit is computed into retained earnings."""
    moved = movement(db, None, as_of)
    year_start = date(as_of.year, 1, 1)
    current = earnings(db, year_start, as_of)
    prior = earnings(db, None, year_start - timedelta(days=1))
    groups = {"current_assets": [], "non_current_assets": [], "current_liabilities": [], "non_current_liabilities": [], "equity": []}
    totals = {k: ZERO for k in groups}
    for a in chart(db):
        if a["kind"] not in ("asset", "liability", "equity") or a["id"] not in moved:
            continue
        d, c = moved[a["id"]]
        value = normal_balance(a["kind"], d, c)
        if a["kind"] == "equity":
            key = "equity"
        else:
            key = ("current_" if a["term"] == "current" else "non_current_") + ("assets" if a["kind"] == "asset" else "liabilities")
        groups[key].append({"account_id": a["id"], "code": a["code"], "name": a["name"], "amount": s(value)})
        totals[key] += value
    groups["equity"].append({"account_id": None, "code": "", "name": "Prior years' earnings", "amount": s(prior)})
    groups["equity"].append({"account_id": None, "code": "", "name": "Current year earnings", "amount": s(current)})
    totals["equity"] += prior + current
    assets = totals["current_assets"] + totals["non_current_assets"]
    liabilities = totals["current_liabilities"] + totals["non_current_liabilities"]
    ar = open_items(db, "receivable", as_of=as_of)
    return {
        "as_of": as_of.isoformat(),
        **groups,
        "totals": {k: s(v) for k, v in totals.items()},
        "total_assets": s(assets),
        "total_liabilities": s(liabilities),
        "total_equity": s(totals["equity"]),
        "total_liabilities_and_equity": s(liabilities + totals["equity"]),
        "balanced": assets == liabilities + totals["equity"],
        "customer_credits": s(sum((Decimal(i["residual"]) for i in ar if i["side"] == "credit"), ZERO)),
    }


def cash_ids(db):
    return list(db.scalars(select(accounts.c.id).where(accounts.c.control.in_(CASH_CONTROLS))))


def cash_balance(db, as_of: date, account_ids=None):
    ids = account_ids or cash_ids(db)
    moved = movement(db, None, as_of, lines.c.account_id.in_(ids))
    return sum((d - c for d, c in moved.values()), ZERO)


def cash_flow(db, start: date, end: date):
    """Direct method. Transfers are internal; opening entries form part of opening cash."""
    ids = cash_ids(db)
    flows = movement(db, start, end, lines.c.account_id.in_(ids), by=(lines.c.cash_flow,))
    before = cash_balance(db, start - timedelta(days=1), ids)
    od, oc = flows.get("opening", (ZERO, ZERO))
    opening = before + od - oc
    classes = {}
    net = ZERO
    for cls in ("operating", "investing", "financing"):
        d, c = flows.get(cls, (ZERO, ZERO))
        classes[cls] = {"inflows": s(d), "outflows": s(c), "net": s(d - c)}
        net += d - c
    idd, ic = flows.get("internal", (ZERO, ZERO))
    closing = cash_balance(db, end, ids)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "opening_cash": s(opening),
        **classes,
        "net_change": s(net),
        "internal_transfers": s(idd),
        "internal_net": s(idd - ic),
        "closing_cash": s(closing),
        "reconciles": opening + net == closing,
    }


def general_ledger(db, account_id, start: date, end: date):
    a = account(db, account_id)
    od, oc = movement(db, None, start - timedelta(days=1), lines.c.account_id == account_id).get(account_id, (ZERO, ZERO))
    running = od - oc
    out = []
    rows = db.execute(
        select(
            lines.c.id,
            lines.c.debit,
            lines.c.credit,
            lines.c.memo,
            lines.c.project_id,
            entries.c.effective_date,
            events.c.id.label("event_id"),
            events.c.number,
            events.c.kind,
            events.c.description,
            counterparties.c.name.label("counterparty"),
            projects.c.name.label("project"),
        )
        .join(entries, entries.c.id == lines.c.entry_id)
        .join(events, events.c.id == entries.c.event_id)
        .outerjoin(counterparties, counterparties.c.id == lines.c.counterparty_id)
        .outerjoin(projects, projects.c.id == lines.c.project_id)
        .where(lines.c.account_id == account_id, entries.c.effective_date >= start, entries.c.effective_date <= end)
        .order_by(entries.c.effective_date, entries.c.id, lines.c.line_no)
    ).mappings()
    debit = credit = ZERO
    for r in rows:
        r = dict(r)
        running += r["debit"] - r["credit"]
        debit, credit = debit + r["debit"], credit + r["credit"]
        r.update(debit=s(r["debit"]), credit=s(r["credit"]), balance=s(running))
        out.append(r)
    return {
        "account": {k: a[k] for k in ("id", "code", "name", "kind", "control")},
        "start": start.isoformat(),
        "end": end.isoformat(),
        "opening": s(od - oc),
        "debit": s(debit),
        "credit": s(credit),
        "closing": s(running),
        "rows": out,
    }


def expense_breakdown(db, start: date, end: date):
    expense_ids = list(db.scalars(select(accounts.c.id).where(accounts.c.kind == "expense")))
    moved = movement(db, start, end, lines.c.account_id.in_(expense_ids), by=(lines.c.category_id, lines.c.account_id))
    names = dict(db.execute(select(categories.c.id, categories.c.name)).all())
    acct = {a["id"]: a for a in chart(db)}
    grouped = {}
    for (cat, acc), (d, c) in moved.items():
        key = cat or 0
        g = grouped.setdefault(key, {"category_id": cat, "category": names.get(cat, "Uncategorized"), "amount": ZERO, "accounts": set()})
        g["amount"] += d - c
        g["accounts"].add(acct[acc]["code"] + " " + acct[acc]["name"])
    rows = sorted(grouped.values(), key=lambda g: -g["amount"])
    total = sum((g["amount"] for g in rows), ZERO)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": [dict(g, amount=s(g["amount"]), accounts=sorted(g["accounts"])) for g in rows],
        "total": s(total),
    }


def project_profitability(db, start: date, end: date):
    pl = {a["id"]: a for a in chart(db) if a["kind"] in ("income", "expense")}
    moved = movement(db, start, end, lines.c.account_id.in_(list(pl)), by=(lines.c.project_id, lines.c.account_id))
    names = dict(db.execute(select(projects.c.id, projects.c.name)).all())
    rows = {}
    for (pid, acc), (d, c) in moved.items():
        r = rows.setdefault(pid or 0, {"project_id": pid, "project": names.get(pid, "Unassigned (company)"), "income": ZERO, "costs": ZERO})
        if pl[acc]["kind"] == "income":
            r["income"] += c - d
        else:
            r["costs"] += d - c
    out = sorted(rows.values(), key=lambda r: (r["project_id"] is None, r["project"]))
    total_income = sum((r["income"] for r in out), ZERO)
    total_costs = sum((r["costs"] for r in out), ZERO)
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows": [
            dict(r, income=s(r["income"]), costs=s(r["costs"]), margin=s(r["income"] - r["costs"]))
            for r in out
        ],
        "total_income": s(total_income),
        "total_costs": s(total_costs),
        "total_margin": s(total_income - total_costs),
    }


def project_summary(db, project_id):
    pl = {a["id"]: a for a in chart(db) if a["kind"] in ("income", "expense")}
    moved = movement(db, None, None, lines.c.project_id == project_id, lines.c.account_id.in_(list(pl)))
    income = sum((c - d for i, (d, c) in moved.items() if pl[i]["kind"] == "income"), ZERO)
    costs = sum((d - c for i, (d, c) in moved.items() if pl[i]["kind"] == "expense"), ZERO)
    return {"revenue": s(income), "costs": s(costs), "margin": s(income - costs)}


def monthly_trend(db, end: date, months=6):
    start = add_months(end.replace(day=1), -(months - 1), 1)
    pl = {a["id"]: a for a in chart(db) if a["kind"] in ("income", "expense")}
    stmt = (
        select(
            func.date_format(entries.c.effective_date, "%Y-%m"),
            lines.c.account_id,
            func.sum(lines.c.debit),
            func.sum(lines.c.credit),
        )
        .join(entries, entries.c.id == lines.c.entry_id)
        .where(entries.c.effective_date >= start, entries.c.effective_date <= end, lines.c.account_id.in_(list(pl)))
        .group_by(func.date_format(entries.c.effective_date, "%Y-%m"), lines.c.account_id)
    )
    data = {}
    for month, acc, d, c in db.execute(stmt):
        m = data.setdefault(month, {"revenue": ZERO, "expenses": ZERO})
        if pl[acc]["kind"] == "income":
            m["revenue"] += q(c) - q(d)
        else:
            m["expenses"] += q(d) - q(c)
    out = []
    for i in range(months):
        m = add_months(start, i, 1)
        key = m.strftime("%Y-%m")
        v = data.get(key, {"revenue": ZERO, "expenses": ZERO})
        out.append({"month": m.strftime("%b %Y"), "key": key, "revenue": s(v["revenue"]), "expenses": s(v["expenses"]), "profit": s(v["revenue"] - v["expenses"])})
    return out


def account_balances(db, as_of: date):
    moved = movement(db, None, as_of)
    out = []
    for a in chart(db):
        d, c = moved.get(a["id"], (ZERO, ZERO))
        a["balance"] = s(normal_balance(a["kind"], d, c))
        a["posted"] = a["id"] in moved
        out.append(a)
    return out


def control_tie_out(db, control, as_of: date):
    """Control-account balance equals the signed sum of its open items."""
    ids = list(db.scalars(select(accounts.c.id).where(accounts.c.control == control)))
    moved = movement(db, None, as_of, lines.c.account_id.in_(ids)) if ids else {}
    ledger = sum((d - c for d, c in moved.values()), ZERO)
    items = sum(
        (Decimal(i["residual"]) * (1 if i["side"] == "debit" else -1) for i in open_items(db, control, as_of=as_of)),
        ZERO,
    )
    return {"ledger": s(ledger), "open_items": s(items), "ties": ledger == items}
