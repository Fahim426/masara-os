"""Phase 4 accounting: golden-ledger reconciliation, controls, permissions and concurrency.

Runs only against the isolated test schema. Each test starts and ends with
empty books (transactional finance tables are truncated by the migration
account; the chart of accounts and categories are configuration and stay).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import DBAPIError
from backend.config import ORIGIN, PREFIX, db_url
from backend.crm import today
from backend.main import app
from backend.security import COOKIE
from migrations.crm_v3 import tables as crm_tables
from migrations.projects_v5 import tables as project_tables
from conftest import sign_in
from ledger_reset import wipe

F = PREFIX + "/finance"
D = Decimal


class Founder:
    def __init__(self, account):
        self.c = TestClient(app, base_url=ORIGIN)
        assert sign_in(self.c, account).status_code == 200
        self.me = self.c.get(PREFIX + "/me").json()
        self.h = {"origin": ORIGIN, "X-CSRF-Token": self.me["csrf"]}

    def post(self, path, body=None, key=None, prefix=F):
        return self.c.post(prefix + path, json=body, headers={**self.h, "Idempotency-Key": key or str(uuid4())})

    def patch(self, path, body, prefix=F):
        return self.c.patch(prefix + path, json=body, headers=self.h)

    def get(self, path, prefix=F):
        return self.c.get(prefix + path)

    def ok(self, path, body=None, status=201, **kw):
        r = self.post(path, body, **kw)
        assert r.status_code == status, r.text
        return r.json()

    def data(self, path, **kw):
        r = self.get(path, **kw)
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def books(admin_db, accounts):
    with admin_db.begin() as db:
        last = {t.name: db.scalar(select(func.max(t.c.id))) or 0 for t in [*crm_tables, *project_tables]}
    wipe(admin_db)
    nora, amir, leila = Founder(accounts[0]), Founder(accounts[1]), Founder(accounts[2])
    assert nora.me["canWriteFinance"] and not amir.me["canWriteFinance"]
    ids = {a["code"]: a["id"] for a in nora.data("/accounts")}
    cats = {c["code"]: c["id"] for c in nora.data("/categories")}
    yield nora, amir, leila, ids, cats
    wipe(admin_db)
    with admin_db.begin() as db:
        for t in reversed(project_tables):
            if t.name == "tasks":
                db.execute(t.delete().where(t.c.id > last[t.name], t.c.parent_id.is_not(None)))
            db.execute(t.delete().where(t.c.id > last[t.name]))
        for t in reversed(crm_tables):
            db.execute(t.delete().where(t.c.id > last[t.name]))


def client_and_project(f):
    lead = f.ok("leads", {"name": "Harbour Co " + uuid4().hex[:6]}, status=200, prefix=PREFIX + "/crm/")["id"]
    client_id = f.ok(f"leads/{lead}/convert", {"version": 1}, status=200, prefix=PREFIX + "/crm/")["client_id"]
    project = f.ok("", {"name": "Harbour portal", "client_id": client_id}, status=200, prefix=PREFIX + "/projects")["id"]
    return client_id, project


def ar_line(f, event_id, control="receivable"):
    ev = f.data(f"/events/{event_id}")
    return next(l["id"] for l in ev["lines"] if l["control"] == control)


def raw_balances(engine, end):
    """Independent arithmetic straight from journal rows (no application code)."""
    with engine.connect() as db:
        out = {}
        for code, d, c in db.execute(
            text(
                "SELECT a.code, SUM(l.debit), SUM(l.credit) FROM journal_lines l "
                "JOIN journal_entries e ON e.id=l.entry_id JOIN accounts a ON a.id=l.account_id "
                "WHERE e.effective_date <= :end GROUP BY a.code"
            ),
            {"end": end},
        ):
            out[code] = D(d) - D(c)
        return out


# ---------- the golden ledger ----------


def build_golden(nora, amir, ids, cats):
    client_id, project = client_and_project(amir)
    bank, cash = ids["1010"], ids["1000"]
    nora.ok("/transactions/opening", {
        "date": "2026-09-01", "description": "Opening balances at cutover",
        "lines": [
            {"account_id": bank, "side": "debit", "amount": "50000.00"},
            {"account_id": cash, "side": "debit", "amount": "1000.00"},
            {"account_id": ids["3000"], "side": "credit", "amount": "51000.00"},
        ],
    })
    inv = nora.ok("/transactions/income", {
        "date": "2026-09-05", "amount": "10000.00", "description": "Portal milestone 1", "reference": "M1",
        "client_id": client_id, "project_id": project, "treatment": "receivable", "due_date": "2026-10-05",
    })
    hosting = nora.ok("/transactions/expense", {
        "date": "2026-09-10", "amount": "200.00", "category_id": cats["HOST"], "description": "Cloud hosting September",
        "supplier": "Cloudway", "treatment": "paid", "cash_account_id": cash, "reference": "CW-0910",
    })
    bill = nora.ok("/transactions/expense", {
        "date": "2026-09-15", "amount": "1000.00", "category_id": cats["SUBCON"], "description": "Design subcontract",
        "supplier": "Pixel Studio", "reference": "PS-101", "project_id": project, "treatment": "payable", "due_date": "2026-10-15",
    })
    customer = nora.data("/counterparties?kind=customer")[0]["id"]
    receipt = nora.ok("/transactions/receipt", {
        "date": "2026-09-20", "cash_account_id": bank, "counterparty_id": customer, "amount": "4000.00",
        "reference": "BANK-0920-01", "allocations": [{"line_id": ar_line(nora, inv["id"]), "amount": "4000.00"}],
    })
    assert receipt["allocations"][0]["remaining"] == "6000.00"
    supplier = nora.data("/counterparties?kind=supplier&q=Pixel")[0]["id"]
    pay = nora.ok("/transactions/payment", {
        "date": "2026-10-05", "cash_account_id": bank, "counterparty_id": supplier, "amount": "600.00",
        "reference": "BANK-1005-01", "allocations": [{"line_id": ar_line(nora, bill["id"], "payable"), "amount": "600.00"}],
    })
    assert pay["allocations"][0]["remaining"] == "400.00"
    nora.ok("/transactions/transfer", {"date": "2026-10-06", "from_account_id": bank, "to_account_id": cash, "amount": "500.00", "reference": "TR-1006"})
    nora.ok("/transactions/income", {
        "date": "2026-10-10", "amount": "3000.00", "description": "Phase 2 advance", "counterparty_id": customer,
        "project_id": project, "treatment": "advance", "cash_account_id": bank, "reference": "BANK-1010-01",
    })
    prepaid = nora.ok("/transactions/expense", {
        "date": "2026-10-01", "amount": "1200.00", "category_id": cats["SUBS"], "description": "Design suite annual licence",
        "supplier": "Suiteco", "treatment": "paid", "cash_account_id": bank, "reference": "SC-2026",
        "prepaid_months": 12, "prepaid_start": "2026-10-01",
    })
    nora.ok("/transactions/journal", {
        "date": "2026-10-12", "description": "Laptop purchase", "reference": "EQ-1",
        "lines": [{"account_id": ids["1500"], "side": "debit", "amount": "2500.00"}, {"account_id": bank, "side": "credit", "amount": "2500.00"}],
    })
    nora.ok("/transactions/journal", {
        "date": "2026-10-15", "description": "Additional founder capital", "reference": "CAP-1",
        "lines": [{"account_id": bank, "side": "debit", "amount": "5000.00"}, {"account_id": ids["3000"], "side": "credit", "amount": "5000.00"}],
    })
    req = amir.ok("/requests", {
        "title": "Client visit taxi", "amount": "150.00", "expense_date": "2026-10-20", "category_id": cats["TRAVEL"],
        "paid_by": "claimant", "description": "Taxi to Harbour Co workshop", "receipt_note": "Taxi receipt photo", "project_id": None, "submit": True,
    })
    detail = nora.data(f"/requests/{req['id']}")
    assert detail["status"] == "submitted"
    nora.ok(f"/requests/{req['id']}/approve", {"version": detail["version"]}, status=200)
    detail = nora.data(f"/requests/{req['id']}")
    recorded = nora.ok(f"/requests/{req['id']}/record", {
        "version": detail["version"], "date": "2026-10-21", "treatment": "payable", "reimburse_from": bank,
    })
    assert recorded["reimbursement"]
    nora.ok("/transactions/advance-recognition", {"date": "2026-11-05", "counterparty_id": customer, "amount": "2000.00", "project_id": project})
    schedule = nora.data("/prepaid")[0]
    assert schedule["event_id"] == prepaid["id"]
    rec = nora.ok(f"/prepaid/{schedule['id']}/recognize", {"through": "2026-11-30"})
    assert [p["amount"] for p in rec["posted"]] == ["100.00", "100.00"]
    wrong = nora.ok("/transactions/expense", {
        "date": "2026-11-10", "amount": "300.00", "category_id": cats["MKT"], "description": "Duplicate ad spend entry",
        "treatment": "paid", "cash_account_id": bank,
    })
    nora.ok(f"/events/{wrong['id']}/reverse", {"date": "2026-11-11", "reason": "Entered twice"})
    return {"client": client_id, "project": project, "customer": customer, "supplier": supplier, "invoice": inv, "hosting": hosting, "bill": bill}


def test_golden_ledger_reconciles(books, admin_db):
    nora, amir, leila, ids, cats = books
    g = build_golden(nora, amir, ids, cats)
    end = "2026-11-30"

    # Every posted entry is balanced, straight from the rows.
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM (SELECT entry_id FROM journal_lines GROUP BY entry_id HAVING SUM(debit) <> SUM(credit)) x")) == 0
        assert db.scalar(text("SELECT COUNT(*) FROM finance_events")) == db.scalar(text("SELECT COUNT(*) FROM journal_entries"))

    raw = raw_balances(admin_db, end)
    expected = {
        "1010": D("57050.00"), "1000": D("1300.00"), "1100": D("6000.00"), "1200": D("1000.00"),
        "1500": D("2500.00"), "2000": D("-400.00"), "2200": D("-1000.00"), "3000": D("-56000.00"),
        "4000": D("-12000.00"), "5000": D("1000.00"), "6100": D("400.00"), "6500": D("150.00"), "6300": D("0.00"),
    }
    assert raw == expected
    assert sum(raw.values()) == 0

    tb = leila.data(f"/reports/trial-balance?start=2026-09-01&end={end}")
    assert tb["balanced"] and tb["totals"]["closing_debit"] == tb["totals"]["closing_credit"] == "69400.00"
    for row in tb["rows"]:
        assert D(row["closing_debit"]) - D(row["closing_credit"]) == raw[row["code"]]

    pl = leila.data(f"/reports/profit-and-loss?start=2026-09-01&end={end}")
    assert (pl["total_income"], pl["total_direct_costs"], pl["gross_profit"], pl["total_operating_expenses"], pl["net_profit"]) == (
        "12000.00", "1000.00", "11000.00", "550.00", "10450.00")
    assert D(pl["net_profit"]) == -sum(v for k, v in raw.items() if k[0] in "456")

    bs = leila.data(f"/reports/balance-sheet?as_of={end}")
    assert bs["balanced"] and bs["total_assets"] == "67850.00"
    assert bs["total_liabilities"] == "1400.00" and bs["total_equity"] == "66450.00"
    current = next(r for r in bs["equity"] if r["name"] == "Current year earnings")
    assert current["amount"] == pl["net_profit"]

    cf = leila.data(f"/reports/cash-flow?start=2026-09-01&end={end}")
    assert cf["opening_cash"] == "51000.00" and cf["closing_cash"] == "58350.00" and cf["reconciles"]
    assert (cf["operating"]["net"], cf["investing"]["net"], cf["financing"]["net"]) == ("4850.00", "-2500.00", "5000.00")
    assert cf["internal_transfers"] == "500.00" and cf["internal_net"] == "0.00"
    assert D(cf["closing_cash"]) == raw["1010"] + raw["1000"]

    gl = leila.data(f"/reports/general-ledger?account_id={ids['1100']}&start=2026-09-01&end={end}")
    assert gl["closing"] == "6000.00" and [r["balance"] for r in gl["rows"]] == ["10000.00", "6000.00"]

    ar = leila.data(f"/reports/aging-receivables?as_of={end}")
    assert ar["total"] == "6000.00" and ar["buckets"]["31-60"] == "6000.00"
    ap = leila.data(f"/reports/aging-payables?as_of={end}")
    assert ap["total"] == "400.00" and ap["unapplied_total"] == "0.00"

    profit = leila.data(f"/reports/project-profitability?start=2026-09-01&end={end}")
    harbour = next(r for r in profit["rows"] if r["project_id"] == g["project"])
    assert (harbour["income"], harbour["costs"], harbour["margin"]) == ("12000.00", "1000.00", "11000.00")
    assert profit["total_margin"] == pl["net_profit"]
    project = amir.data(f"/{g['project']}", prefix=PREFIX + "/projects")
    assert project["profitability"]["revenue"] == "12000.00" and project["profitability"]["budget"] is None

    breakdown = leila.data(f"/reports/expense-breakdown?start=2026-09-01&end={end}")
    assert breakdown["total"] == "1550.00"
    advances = leila.data("/advances")
    assert advances == [{"counterparty_id": g["customer"], "name": advances[0]["name"], "balance": "1000.00"}]

    csv_tb = leila.get(f"/reports/trial-balance.csv?start=2026-09-01&end={end}")
    assert csv_tb.status_code == 200 and "69400.00" in csv_tb.text and "Provisional" in csv_tb.text


def cover_statement(founder, account_id, start, end, reference, balance="0.00"):
    """Import and finalize a statement with no cleared lines: every book movement stays uncleared."""
    st = founder.ok("/statements", {"account_id": account_id, "reference": reference, "start_date": start, "end_date": end,
                                    "opening": balance, "closing": balance, "lines": []})
    founder.ok(f"/statements/{st['id']}/finalize", {}, status=200)
    return st


def test_period_close_locks_and_reversal_moves_forward(books, admin_db):
    nora, amir, leila, ids, cats = books
    g = build_golden(nora, amir, ids, cats)
    periods = {p["start_date"]: p for p in nora.data("/periods")}
    assert set(periods) >= {"2026-09-01", "2026-10-01", "2026-11-01"}
    assert nora.post(f"/periods/{periods['2026-10-01']['id']}/close").status_code == 409  # September first
    # A month with bank activity cannot close until finalized statements cover every day of it.
    uncovered = nora.post(f"/periods/{periods['2026-09-01']['id']}/close")
    assert uncovered.status_code == 409 and "1010" in uncovered.json()["detail"]
    cover_statement(nora, ids["1010"], "2026-09-01", "2026-09-15", "SEP-A", "50000.00")
    gap = nora.post(f"/periods/{periods['2026-09-01']['id']}/close")
    assert gap.status_code == 409 and "2026-09-16 to 2026-09-30" in gap.json()["detail"]
    cover_statement(nora, ids["1010"], "2026-09-16", "2026-09-30", "SEP-B", "50000.00")
    closed = nora.post(f"/periods/{periods['2026-09-01']['id']}/close")
    assert closed.status_code == 200, closed.text
    assert closed.json()["checks"]["trial_balance_balanced"]

    with admin_db.connect() as db:
        before = db.scalar(text("SELECT COUNT(*) FROM finance_events")), db.scalar(text("SELECT next FROM number_series"))
    late = nora.post("/transactions/expense", {
        "date": "2026-09-30", "amount": "50.00", "category_id": cats["BANK"], "description": "Late bank fee",
        "treatment": "paid", "cash_account_id": ids["1010"],
    })
    assert late.status_code == 409 and "closed" in late.json()["detail"]
    # Reversal of a September event must be dated in an open period.
    assert nora.post(f"/events/{g['hosting']['id']}/reverse", {"date": "2026-09-25", "reason": "Wrong account"}).status_code == 409
    with admin_db.connect() as db:
        assert (db.scalar(text("SELECT COUNT(*) FROM finance_events")), db.scalar(text("SELECT next FROM number_series"))) == before
    fixed = nora.ok(f"/events/{g['hosting']['id']}/reverse", {"date": "2026-10-01", "reason": "Wrong account"})
    detail = nora.data(f"/events/{g['hosting']['id']}")
    assert detail["reversed_by"] == fixed["number"]
    # The original stays in the closed period, untouched.
    assert detail["entry"]["period_id"] == periods["2026-09-01"]["id"]
    with admin_db.connect() as db:
        with pytest.raises(DBAPIError):
            db.execute(text("UPDATE periods SET status='open' WHERE start_date='2026-09-01'"))
        db.rollback()
    assert nora.post(f"/periods/{periods['2026-09-01']['id']}/close").status_code == 409


def test_reversal_rules_reopen_items(books):
    nora, amir, leila, ids, cats = books
    g = build_golden(nora, amir, ids, cats)
    # An invoice with an allocated receipt cannot be reversed until the receipt is reversed.
    blocked = nora.post(f"/events/{g['invoice']['id']}/reverse", {"date": "2026-11-20", "reason": "Wrong client"})
    assert blocked.status_code == 409 and "Reverse the receipts" in blocked.json()["detail"]
    receipt = nora.data("/events?kind=receipt")["items"][0]
    nora.ok(f"/events/{receipt['id']}/reverse", {"date": "2026-11-20", "reason": "Bounced transfer"})
    items = nora.data(f"/open-items?control=receivable&counterparty_id={g['customer']}")
    assert [i["residual"] for i in items if i["side"] == "debit"] == ["10000.00"]
    nora.ok(f"/events/{g['invoice']['id']}/reverse", {"date": "2026-11-21", "reason": "Wrong client"})
    assert nora.data(f"/open-items?control=receivable&counterparty_id={g['customer']}") == []
    again = nora.post(f"/events/{g['invoice']['id']}/reverse", {"date": "2026-11-21", "reason": "Twice"})
    assert again.status_code == 409
    rev = nora.data("/events?kind=reversal")["items"][0]
    assert nora.post(f"/events/{rev['id']}/reverse", {"date": "2026-11-21", "reason": "Undo"}).status_code == 409
    # The supplier reference is free again once its bill is reversed.
    nora.ok("/events/{}/reverse".format(nora.data(f"/events?kind=payment&counterparty_id={g['supplier']}")["items"][0]["id"]), {"date": "2026-11-22", "reason": "Recall"})
    nora.ok(f"/events/{g['bill']['id']}/reverse", {"date": "2026-11-22", "reason": "Wrong amount"})
    redo = nora.ok("/transactions/expense", {
        "date": "2026-11-22", "amount": "1100.00", "category_id": cats["SUBCON"], "description": "Design subcontract corrected",
        "supplier": "Pixel Studio", "reference": "PS-101", "treatment": "payable",
    })
    assert redo["number"]
    tb = leila.data("/reports/trial-balance?start=2026-09-01&end=" + today().isoformat())
    assert tb["balanced"]


def test_controls_reject_bad_postings(books, admin_db):
    nora, amir, leila, ids, cats = books
    bank = ids["1010"]
    with admin_db.connect() as db:
        start = db.scalar(text("SELECT next FROM number_series"))
    cases = [
        ("/transactions/journal", {"date": "2026-11-02", "description": "Unbalanced", "lines": [
            {"account_id": ids["6400"], "side": "debit", "amount": "100.00"}, {"account_id": bank, "side": "credit", "amount": "90.00"}]}, 422),
        ("/transactions/journal", {"date": "2026-11-02", "description": "Touches AR", "lines": [
            {"account_id": ids["1100"], "side": "debit", "amount": "100.00"}, {"account_id": ids["4000"], "side": "credit", "amount": "100.00"}]}, 422),
        ("/transactions/journal", {"date": "2026-11-02", "description": "Float amount", "lines": [
            {"account_id": ids["6400"], "side": "debit", "amount": 100.0}, {"account_id": bank, "side": "credit", "amount": 100.0}]}, 422),
        ("/transactions/journal", {"date": "2026-11-02", "description": "Inactive VAT", "lines": [
            {"account_id": ids["1150"], "side": "debit", "amount": "5.00"}, {"account_id": bank, "side": "credit", "amount": "5.00"}]}, 422),
        ("/transactions/expense", {"date": (today() + timedelta(days=2)).isoformat(), "amount": "10.00", "category_id": cats["OFFICE"],
                                   "description": "Future", "treatment": "paid", "cash_account_id": bank}, 422),
        ("/transactions/expense", {"date": "2026-11-02", "amount": "10.00", "category_id": cats["MISC"],
                                   "description": "Snacks", "treatment": "paid", "cash_account_id": bank}, 422),
        ("/transactions/income", {"date": "2026-11-02", "amount": "10.00", "description": "No customer", "treatment": "receivable"}, 422),
        ("/transactions/expense", {"date": "2026-11-02", "amount": "-10.00", "category_id": cats["OFFICE"],
                                   "description": "Negative", "treatment": "paid", "cash_account_id": bank}, 422),
    ]
    for path, body, status in cases:
        r = nora.post(path, body)
        assert r.status_code == status, (body["description"], r.text)
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM finance_events")) == 0
        assert db.scalar(text("SELECT COUNT(*) FROM posting_lines")) == 0
        assert db.scalar(text("SELECT next FROM number_series")) == start
    # A documented exception satisfies the miscellaneous-expense evidence rule.
    nora.ok("/transactions/expense", {"date": "2026-11-02", "amount": "10.00", "category_id": cats["MISC"],
                                      "description": "Team snacks for the client workshop", "evidence_note": "Vendor gave no receipt",
                                      "treatment": "paid", "cash_account_id": bank})


def test_database_gateway_is_the_only_ledger_writer(books, admin_db):
    nora, amir, leila, ids, cats = books
    ev = nora.ok("/transactions/expense", {"date": "2026-11-03", "amount": "75.00", "category_id": cats["BANK"],
                                           "description": "Card fees", "treatment": "paid", "cash_account_id": ids["1010"]})
    runtime = create_engine(db_url())
    try:
        with runtime.connect() as db:
            for sql in (
                "INSERT INTO journal_lines(entry_id,line_no,account_id,debit,credit,memo) VALUES (1,9,1,1,0,'x')",
                "UPDATE journal_lines SET debit=debit+1",
                "DELETE FROM journal_entries",
                "UPDATE finance_events SET amount=1",
                "UPDATE periods SET status='closed'",
            ):
                with pytest.raises(DBAPIError) as denied:
                    db.execute(text(sql))
                assert denied.value.orig.args[0] in (1142, 1143), sql
                db.rollback()
            # The routine refuses an unbalanced batch and leaves nothing behind.
            db.execute(text(
                "INSERT INTO finance_events(number,kind,effective_date,amount,prepared_by,posted_at) "
                "VALUES ('PROBE-1','journal','2026-11-03',10,1,UTC_TIMESTAMP())"))
            event = db.execute(text("SELECT id FROM finance_events WHERE number='PROBE-1'")).scalar()
            db.execute(text("INSERT INTO posting_lines(batch,line_no,account_id,debit,credit,memo) VALUES ('b-1',1,:a,10,0,''),('b-1',2,:b,0,9,'')"),
                       {"a": ids["6400"], "b": ids["1010"]})
            # The runtime identity alone cannot post: the routine needs the seat holder's own live
            # session on the connection, and the event's preparer must be that same founder.
            with pytest.raises(DBAPIError) as unbound:
                db.execute(text("CALL post_entry('b-1', :e)"), {"e": event})
            assert "signed-in finance founder" in str(unbound.value.orig.args[1])
            db.execute(text("SET @masara_session = :r"), {"r": leila.c.cookies.get(COOKIE)})
            with pytest.raises(DBAPIError) as other:
                db.execute(text("CALL post_entry('b-1', :e)"), {"e": event})
            assert "signed-in finance founder" in str(other.value.orig.args[1])
            db.execute(text("SET @masara_session = :r"), {"r": nora.c.cookies.get(COOKIE)})
            with pytest.raises(DBAPIError) as bad:
                db.execute(text("CALL post_entry('b-1', :e)"), {"e": event})
            assert bad.value.orig.args[0] == 1644 and "equal total debits" in str(bad.value.orig.args[1])
            db.rollback()
            db.execute(text("SET @masara_session = NULL"))
            assert db.scalar(text("SELECT COUNT(*) FROM posting_lines")) == 0
            assert db.scalar(text("SELECT COUNT(*) FROM finance_events WHERE number='PROBE-1'")) == 0
    finally:
        runtime.dispose()
    # Even the migration account cannot alter posted rows: triggers refuse.
    with admin_db.connect() as db:
        for sql in ("UPDATE journal_lines SET memo='edited'", "DELETE FROM journal_entries", "UPDATE finance_events SET description='x'"):
            with pytest.raises(DBAPIError) as refused:
                db.execute(text(sql))
            assert refused.value.orig.args[0] == 1644
            db.rollback()
    assert nora.data(f"/events/{ev['id']}")["amount"] == "75.00"


def test_founder_permissions(books, admin_db):
    nora, amir, leila, ids, cats = books
    body = {"date": "2026-11-04", "amount": "20.00", "category_id": cats["OFFICE"], "description": "Stationery",
            "treatment": "paid", "cash_account_id": ids["1000"]}
    for founder in (amir, leila):
        assert founder.post("/transactions/expense", body).status_code == 403
        assert founder.post("/accounts", {"code": "1020", "name": "Savings", "kind": "asset", "control": "bank"}).status_code == 403
        assert founder.post("/periods/1/close").status_code == 403
        assert founder.data("/overview")["can_write"] is False
        assert founder.get("/reports/balance-sheet").status_code == 200
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM finance_events")) == 0
        assert db.scalar(text("SELECT action FROM audit_events ORDER BY id DESC LIMIT 1")) == "finance.write.denied"
    req = leila.ok("/requests", {"title": "Courier to client", "amount": "45.00", "expense_date": "2026-11-04",
                                 "category_id": cats["MISC-COUR"], "description": "Signed contract courier", "receipt_note": "Courier slip"})
    # Drafts are private; submission is the claimant's own action.
    assert amir.get(f"/requests/{req['id']}").status_code == 404
    assert amir.post(f"/requests/{req['id']}/submit", {"version": 1}).status_code == 404
    assert leila.post(f"/requests/{req['id']}/submit", {"version": 1}, ).status_code == 200
    assert amir.post(f"/requests/{req['id']}/approve", {"version": 2}).status_code == 403
    assert leila.post(f"/requests/{req['id']}/approve", {"version": 2}).status_code == 403
    assert nora.post(f"/requests/{req['id']}/return", {"version": 2, "note": ""}).status_code == 422
    assert nora.post(f"/requests/{req['id']}/return", {"version": 2, "note": "Add the courier slip number"}).status_code == 200
    assert leila.patch(f"/requests/{req['id']}", {"version": 3, "receipt_note": "Slip AX-881"}).status_code == 200
    assert leila.post(f"/requests/{req['id']}/submit", {"version": 4}).status_code == 200
    record = {"version": 5, "date": "2026-11-05", "treatment": "paid", "cash_account_id": ids["1000"]}
    assert nora.post(f"/requests/{req['id']}/record", record).status_code == 409  # approve first
    assert nora.post(f"/requests/{req['id']}/approve", {"version": 5}).status_code == 200
    assert leila.post(f"/requests/{req['id']}/record", {**record, "version": 6}).status_code == 403
    ev = nora.ok(f"/requests/{req['id']}/record", {**record, "version": 6})
    history = [h["action"] for h in leila.data(f"/requests/{req['id']}")["history"]]
    assert history == ["created", "submitted", "returned", "edited", "submitted", "approved", "recorded"]
    assert nora.data(f"/events/{ev['id']}")["request_id"] == req["id"]
    # A finance founder approving their own claim is allowed and disclosed.
    # Approval needs a receipt or a documented exception; self-approval also needs a justification.
    own = nora.ok("/requests", {"title": "Bank token", "amount": "30.00", "expense_date": "2026-11-05", "category_id": cats["BANK"], "submit": True})
    assert nora.post(f"/requests/{own['id']}/approve", {"version": 2, "note": "Bank token renewal"}).status_code == 422
    nora.ok(f"/requests/{own['id']}/withdraw", {"version": 2}, status=200)
    own = nora.ok("/requests", {"title": "Bank token", "amount": "30.00", "expense_date": "2026-11-05", "category_id": cats["BANK"],
                                "receipt_note": "Bank SMS confirmation", "submit": True})
    assert nora.post(f"/requests/{own['id']}/approve", {"version": 2}).status_code == 422
    decided = nora.ok(f"/requests/{own['id']}/approve", {"version": 2, "note": "Bank token renewal, receipt by SMS"}, status=200)
    assert decided["self_approved"] is True
    feed = leila.data("/alerts")["transparency"]
    assert feed[0]["kind"] == "self_approved" and "Bank token" in feed[0]["summary"]
    # Seat transfer takes effect on the next request; the former holder cannot post.
    with admin_db.begin() as db:
        db.execute(text("UPDATE finance_seat SET holder=3 WHERE id=1"))
    assert nora.post("/transactions/expense", body).status_code == 403
    assert leila.post("/transactions/expense", body).status_code == 201


def test_idempotency_and_business_uniqueness(books, admin_db):
    nora, amir, leila, ids, cats = books
    key = str(uuid4())
    body = {"date": "2026-11-06", "amount": "999.00", "category_id": cats["PROF"], "description": "Audit fee",
            "supplier": "Ledger LLP", "reference": "LL-77", "treatment": "payable"}
    first = nora.post("/transactions/expense", body, key=key)
    replay = nora.post("/transactions/expense", body, key=key)
    assert first.status_code == 201 and replay.json() == first.json()
    assert nora.post("/transactions/expense", {**body, "amount": "1.00"}, key=key).status_code == 409
    duplicate = nora.post("/transactions/expense", body)
    assert duplicate.status_code == 409 and first.json()["number"] in duplicate.json()["detail"]
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM finance_events")) == 1


def test_concurrent_posting_and_close(books, admin_db, accounts):
    nora, amir, leila, ids, cats = books
    sessions = [Founder(accounts[0]) for _ in range(3)]

    def expense(f, ref):
        return f.post("/transactions/expense", {"date": "2026-10-20", "amount": "10.00", "category_id": cats["OFFICE"],
                                                "description": "Concurrent " + ref, "supplier": "Same Supplier",
                                                "reference": ref, "treatment": "payable"}).status_code

    with ThreadPoolExecutor(3) as pool:
        distinct = list(pool.map(expense, sessions, ["C-1", "C-2", "C-3"]))
        same = list(pool.map(expense, sessions, ["DUP-1"] * 3))
    assert distinct == [201, 201, 201]
    assert sorted(same) == [201, 409, 409]
    with admin_db.connect() as db:
        numbers = sorted(db.scalars(text("SELECT number FROM finance_events")))
    assert numbers == ["FN-000001", "FN-000002", "FN-000003", "FN-000004"]

    period = next(p for p in nora.data("/periods") if p["start_date"] == "2026-10-01")

    def close(f):
        return f.post(f"/periods/{period['id']}/close").status_code

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda f: close(f) if f is sessions[0] else expense(f, "RACE-" + str(id(f))), sessions))
    assert results[0] == 200 and all(r in (201, 409) for r in results[1:])
    with admin_db.connect() as db:
        late = db.scalar(text(
            "SELECT COUNT(*) FROM journal_entries e JOIN periods p ON p.id=e.period_id "
            "WHERE p.status='closed' AND e.posted_at > TIMESTAMPADD(SECOND, 1, p.closed_at)"))
        assert late == 0


def test_bank_reconciliation(books):
    nora, amir, leila, ids, cats = books
    bank = ids["1010"]
    nora.ok("/transactions/opening", {"date": "2026-10-01", "description": "Opening", "lines": [
        {"account_id": bank, "side": "debit", "amount": "1000.00"}, {"account_id": ids["3000"], "side": "credit", "amount": "1000.00"}]})
    fee = nora.ok("/transactions/expense", {"date": "2026-10-03", "amount": "25.00", "category_id": cats["BANK"],
                                            "description": "Account fee", "treatment": "paid", "cash_account_id": bank})
    sale = nora.ok("/transactions/income", {"date": "2026-10-04", "amount": "400.00", "description": "Workshop", "treatment": "received", "cash_account_id": bank})
    late = nora.ok("/transactions/expense", {"date": "2026-10-30", "amount": "60.00", "category_id": cats["OFFICE"],
                                             "description": "Cheque not yet cleared", "treatment": "paid", "cash_account_id": bank})
    bad = nora.post("/statements", {"account_id": bank, "reference": "OCT-26", "start_date": "2026-10-01", "end_date": "2026-10-31",
                                    "opening": "1000.00", "closing": "1300.00", "lines": [{"date": "2026-10-03", "amount": "-25.00"}]})
    assert bad.status_code == 422
    st = nora.ok("/statements", {"account_id": bank, "reference": "OCT-26", "start_date": "2026-10-01", "end_date": "2026-10-31",
                                 "opening": "1000.00", "closing": "1375.00", "lines": [
                                     {"date": "2026-10-03", "description": "FEE", "amount": "-25.00"},
                                     {"date": "2026-10-05", "description": "TRANSFER IN", "amount": "400.00"}]})
    detail = nora.data(f"/statements/{st['id']}")
    assert detail["summary"]["uncleared_total"] == "315.00"  # fee, sale and the uncleared cheque
    cash_line = lambda e: next(l["id"] for l in nora.data(f"/events/{e['id']}")["lines"] if l["account_id"] == bank)
    b1, b2 = [l["id"] for l in detail["lines"]]
    assert nora.post(f"/statements/{st['id']}/matches", {"bank_line_ids": [b1], "cash_line_ids": [cash_line(sale)]}).status_code == 422
    assert nora.post(f"/statements/{st['id']}/finalize").status_code == 409
    nora.ok(f"/statements/{st['id']}/matches", {"bank_line_ids": [b1], "cash_line_ids": [cash_line(fee)]})
    m2 = nora.ok(f"/statements/{st['id']}/matches", {"bank_line_ids": [b2], "cash_line_ids": [cash_line(sale)]})
    assert nora.post(f"/statements/{st['id']}/matches", {"bank_line_ids": [b2], "cash_line_ids": [cash_line(sale)]}).status_code in (409, 422)
    summary = nora.data(f"/statements/{st['id']}")["summary"]
    assert (summary["book_balance"], summary["uncleared_total"], summary["difference"]) == ("1315.00", "-60.00", "0.00")
    assert nora.post(f"/matches/{m2['id']}/release").status_code == 200
    nora.ok(f"/statements/{st['id']}/matches", {"bank_line_ids": [b2], "cash_line_ids": [cash_line(sale)]})
    done = nora.post(f"/statements/{st['id']}/finalize")
    assert done.status_code == 200, done.text
    assert done.json()["summary"]["uncleared"][0]["id"] == cash_line(late)
    assert nora.post(f"/matches/{m2['id']}/release").status_code in (404, 409)
    assert leila.post(f"/statements/{st['id']}/finalize").status_code == 403


def test_subscriptions_and_renewal_reminders(books, admin_db):
    nora, amir, leila, ids, cats = books
    renewal = today() + timedelta(days=10)
    sub = nora.ok("/subscriptions", {"name": "Design suite", "vendor": "Suiteco", "category_id": cats["SUBS"], "amount": "1200.00",
                                     "cadence": "annual", "renewal_date": renewal.isoformat(), "owner_id": 2})
    assert amir.post("/subscriptions", {"name": "Extra seat", "category_id": cats["SUBS"], "amount": "1.00", "cadence": "monthly",
                                        "renewal_date": renewal.isoformat(), "owner_id": 2}).status_code == 403
    for _ in range(3):
        data = leila.data("/subscriptions")
    assert data["estimated_monthly"] == "100.00" and data["estimated_annual"] == "1200.00"
    alert = data["alerts"][0]
    assert alert["days_left"] == 10 and alert["notices"] == [30, 15] and alert["stage"] == "15-day notice"
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM renewal_reminders")) == 0  # reads never write
    assert leila.data("/alerts")["renewals"][0]["id"] == sub["id"]
    # Tracking never posts. A payment request goes to finance for approval.
    req = amir.ok(f"/subscriptions/{sub['id']}/request-payment", {"note": "Annual plan"})
    assert amir.post(f"/subscriptions/{sub['id']}/request-payment", {}).status_code == 409
    assert nora.data(f"/requests/{req['id']}")["status"] == "submitted"
    renewed = nora.ok(f"/subscriptions/{sub['id']}/renew", {"version": 1}, status=200)
    assert renewed["renewal_date"] == date(renewal.year + 1, renewal.month, renewal.day).isoformat()
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM finance_events")) == 0
    assert nora.data("/alerts")["approvals"] == 1 and amir.data("/alerts")["approvals"] == 0
    csv = leila.get("/subscriptions.csv")
    assert csv.status_code == 200 and "Design suite" in csv.text


def test_dashboard_reads_the_ledger(books):
    nora, amir, leila, ids, cats = books
    empty = leila.data("/dashboard", prefix=PREFIX)
    assert empty["demo"] is False and empty["revenue"] == "0.00" and empty["finance"]["has_postings"] is False
    t = today()
    nora.ok("/transactions/income", {"date": t.isoformat(), "amount": "1500.00", "description": "Retainer", "treatment": "received", "cash_account_id": ids["1010"]})
    nora.ok("/transactions/expense", {"date": t.isoformat(), "amount": "250.00", "category_id": cats["HOST"], "description": "Hosting",
                                      "treatment": "paid", "cash_account_id": ids["1010"]})
    dash = leila.data("/dashboard", prefix=PREFIX)
    pl = leila.data(f"/reports/profit-and-loss?start={t.replace(day=1)}&end={t}")
    assert (dash["revenue"], dash["expenses"], dash["profit"]) == (pl["total_income"], pl["total_expenses"], pl["net_profit"]) == ("1500.00", "250.00", "1250.00")
    assert dash["finance"]["cash"] == "1250.00" and dash["trend"][-1]["revenue"] == "1500.00"


@pytest.mark.parametrize("route", ["/overview", "/events", "/reports/trial-balance", "/requests", "/subscriptions", "/files/1"])
def test_finance_requires_session(client, route):
    assert client.get(F + route).status_code == 401
