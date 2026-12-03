"""Phase 5 billing: quotations, invoices, payments, receipts, credit notes and documents.

Worked AED example (Harbour Co):

    Quotation  2,000.00 website + 1,000.00 SEO (100% complimentary) + 83.00 domain
               subtotal 3,083.00, discount 1,000.00, total 2,083.00
    Advance    20% = 416.60 invoiced as a liability (not revenue), then paid in cash
    Final      2,083.00 contract, advance applied 416.60 -> receivable 1,666.40, revenue 2,083.00
    Payments   1,000.00 then 666.40 -> paid, receivable 0.00
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import text
from backend.config import ORIGIN, PREFIX
from backend.crm import today
from backend.numwords import dirhams_in_words
from test_finance import F, Founder, books, client_and_project  # noqa: F401  (fixture re-export)

B = PREFIX + "/billing"
D = Decimal


def line(title, rate, qty="1", kind="none", value="0.00", description=""):
    return dict(title=title, description=description, quantity=qty, rate=rate, discount_kind=kind, discount_value=value)


QUOTE_LINES = [
    line("Website design & development", "2000.00", description="Custom website"),
    line("Basic SEO setup", "1000.00", kind="complimentary"),
    line("Domain registration (1 year)", "83.00"),
]


def quote_body(client_id, **extra):
    return {**dict(client_id=client_id, title="Website", lines=QUOTE_LINES), **extra}


def issued_quote(nora, client_id, project_id=None):
    qid = nora.ok("/quotations", quote_body(client_id, project_id=project_id), prefix=B)["id"]
    nora.ok(f"/quotations/{qid}/issue", {}, prefix=B)
    return qid


def ledger_totals(engine):
    """Independent arithmetic straight from journal rows."""
    with engine.connect() as db:
        rows = db.execute(
            text(
                "SELECT a.code, SUM(l.debit) d, SUM(l.credit) c FROM journal_lines l "
                "JOIN accounts a ON a.id=l.account_id GROUP BY a.code"
            )
        ).all()
    return {r.code: (r.d or D(0)) - (r.c or D(0)) for r in rows}


def bank_id(ids):
    return ids["1010"]


def test_amount_in_words():
    assert dirhams_in_words("2083") == "UAE Dirham Two Thousand Eighty-Three Only"
    assert dirhams_in_words("1.50") == "UAE Dirham One and Fifty Fils Only"
    assert dirhams_in_words("0.50") == "UAE Fifty Fils Only"
    assert dirhams_in_words("1000000") == "UAE Dirham One Million Only"


def test_quotation_lifecycle_and_arithmetic(books):
    nora, amir, leila, ids, cats = books
    client_id, project_id = client_and_project(nora)
    # any founder may prepare a draft; totals are computed on the server
    qid = amir.ok("/quotations", quote_body(client_id), prefix=B)["id"]
    d = nora.data(f"/documents/{qid}", prefix=B)
    assert (d["subtotal"], d["discount_total"], d["total"]) == ("3083.00", "1000.00", "2083.00")
    assert d["status"] == "draft" and d["number"] is None
    # only the finance founder issues
    assert amir.post(f"/quotations/{qid}/issue", {}, prefix=B).status_code == 403
    issued = nora.ok(f"/quotations/{qid}/issue", {}, prefix=B)
    year = today().year
    assert issued["number"] == f"MAS-Q-{year}-001"
    # issued documents cannot be edited
    r = nora.c.put(f"{B}/quotations/{qid}", json=quote_body(client_id, version=1), headers=nora.h)
    assert r.status_code == 409
    # revision supersedes the first on issue, and carries the same base number
    rev = nora.ok(f"/quotations/{qid}/revise", None, prefix=B)
    assert rev["revision"] == 2
    revised = nora.ok(f"/quotations/{rev['id']}/issue", {}, prefix=B)
    assert revised["number"] == f"MAS-Q-{year}-001-R2"
    assert nora.data(f"/documents/{qid}", prefix=B)["status"] == "superseded"
    # percentage and fixed discounts
    body = quote_body(client_id)
    body["lines"] = [line("A", "100.00", "3", "percent", "10"), line("B", "50.00", "1", "fixed", "20.00"), line("C", "10.00", "0.5")]
    pid = nora.ok("/quotations", body, prefix=B)["id"]
    p = nora.data(f"/documents/{pid}", prefix=B)
    assert (p["subtotal"], p["discount_total"], p["total"]) == ("355.00", "50.00", "305.00")
    # invalid discounts are rejected
    body["lines"] = [line("A", "10.00", "1", "percent", "101")]
    assert nora.post("/quotations", body, prefix=B).status_code == 422
    body["lines"] = [line("A", "10.00", "1", "fixed", "11.00")]
    assert nora.post("/quotations", body, prefix=B).status_code == 422
    # decline and accept are mutually exclusive
    rid = nora.ok(f"/quotations/{rev['id']}/accept", dict(accepted_by_name="Client Rep", accepted_on=today().isoformat(), create_project=True, project_name="Harbour build"), prefix=B)
    assert rid["project_id"]
    assert nora.post(f"/quotations/{rev['id']}/reject", {"reason": "Changed mind"}, prefix=B).status_code == 409
    assert nora.data(f"/documents/{rev['id']}", prefix=B)["status"] == "accepted"


def test_golden_billing_cycle_reconciles(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, project_id = client_and_project(nora)
    qid = issued_quote(nora, client_id, project_id)
    nora.ok(f"/quotations/{qid}/accept", dict(accepted_by_name="Client Rep", accepted_on=today().isoformat()), prefix=B)

    # advance invoice: 20% = 416.60, a liability and not revenue
    adv = nora.ok(
        "/invoices",
        dict(client_id=client_id, parent_id=qid, project_id=project_id, inv_type="advance", title="20% advance",
             lines=[line("Advance payment (20%)", "416.60")]),
        prefix=B,
    )
    advance = nora.ok(f"/invoices/{adv['id']}/issue", {}, prefix=B)
    t = ledger_totals(admin_db)
    assert t["1100"] == D("416.60") and t["2200"] == D("-416.60") and "4000" not in t
    assert nora.data(f"/plan/{qid}", prefix=B)["remaining"] == "1666.40"

    # advance paid: receivable cleared, still no revenue
    pay1 = nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="416.60", cash_account_id=bank_id(ids),
                                    reference="TRF-1", allocations=[dict(document_id=adv["id"], amount="416.60")]), prefix=B)
    assert pay1["allocated"] == "416.60" and pay1["advance"] == "0.00"
    t = ledger_totals(admin_db)
    assert t["1010"] == D("416.60") and t["1100"] == 0 and t["2200"] == D("-416.60")

    # final invoice: full scope, advance applied automatically
    fin_body = dict(client_id=client_id, parent_id=qid, project_id=project_id, inv_type="final", title="Website final",
                    lines=QUOTE_LINES)
    fin = nora.ok("/invoices", fin_body, prefix=B)
    draft = nora.data(f"/documents/{fin['id']}", prefix=B)
    assert (draft["total"], draft["advance_applied"], draft["amount_due"]) == ("2083.00", "416.60", "1666.40")
    final = nora.ok(f"/invoices/{fin['id']}/issue", {}, prefix=B)
    assert final["amount_due"] == "1666.40"
    t = ledger_totals(admin_db)
    assert t["4000"] == D("-2083.00")            # revenue recognised once, in full
    assert t["2200"] == 0                        # advance fully released
    assert t["1100"] == D("1666.40")
    # the plan cannot be billed again
    again = nora.ok("/invoices", dict(fin_body, title="dup"), prefix=B)
    assert nora.post(f"/invoices/{again['id']}/issue", {}, prefix=B).status_code == 409

    # partial then final payment
    nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="1000.00", cash_account_id=bank_id(ids),
                              allocations=[dict(document_id=fin["id"], amount="1000.00")]), prefix=B)
    inv = nora.data(f"/documents/{fin['id']}", prefix=B)
    assert inv["state"] == "partial" and inv["balance"] == "666.40"
    over = nora.post("/payments", dict(client_id=client_id, date=today().isoformat(), amount="700.00", cash_account_id=bank_id(ids),
                                       allocations=[dict(document_id=fin["id"], amount="700.00")]), prefix=B)
    assert over.status_code == 409
    done = nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="666.40", cash_account_id=bank_id(ids),
                                     allocations=[dict(document_id=fin["id"], amount="666.40")]), prefix=B)
    assert nora.data(f"/documents/{fin['id']}", prefix=B)["state"] == "paid"
    receipt = nora.data(f"/documents/{done['receipt_id']}", prefix=B)
    assert receipt["kind"] == "receipt" and receipt["total"] == "666.40"

    # statements agree with raw journal arithmetic
    t = ledger_totals(admin_db)
    assert (t["1010"], t["1100"], t["2200"], t["4000"]) == (D("2083.00"), 0, 0, D("-2083.00"))
    start, end = (today().replace(day=1)).isoformat(), today().isoformat()
    pl = nora.data(f"/reports/profit-and-loss?start={start}&end={end}")
    assert pl["net_profit"] == "2083.00"
    bs = nora.data(f"/reports/balance-sheet?as_of={end}")
    assert bs["total_assets"] == "2083.00" and bs["balanced"]
    project = nora.data(f"/reports/project-profitability?start={start}&end={end}")
    row = next(r for r in project["rows"] if r["project_id"] == project_id)
    assert row["income"] == "2083.00"


def test_overpayment_becomes_customer_advance(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="M1", lines=[line("Milestone 1", "500.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    pay = nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="800.00", cash_account_id=bank_id(ids),
                                    allocations=[dict(document_id=inv["id"], amount="500.00")]), prefix=B)
    assert pay["advance"] == "300.00"
    assert nora.data(f"/customers/{client_id}/advance", prefix=B)["advance"] == "300.00"
    t = ledger_totals(admin_db)
    assert (t["1010"], t["2200"], t["4000"], t["1100"]) == (D("800.00"), D("-300.00"), D("-500.00"), 0)
    # the advance can be applied to a later milestone
    inv2 = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="M2", advance_apply="300.00", lines=[line("Milestone 2", "400.00")]), prefix=B)
    nora.ok(f"/invoices/{inv2['id']}/issue", {}, prefix=B)
    d2 = nora.data(f"/documents/{inv2['id']}", prefix=B)
    assert d2["amount_due"] == "100.00" and d2["advance_applied"] == "300.00"
    # applying more than the advance fails
    inv3 = nora.post("/invoices", dict(client_id=client_id, inv_type="milestone", advance_apply="50.00", lines=[line("M3", "100.00")]), prefix=B)
    assert inv3.status_code == 409


def test_credit_note_refund_and_void(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="Work", lines=[line("Work", "1000.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="1000.00", cash_account_id=bank_id(ids),
                              allocations=[dict(document_id=inv["id"], amount="1000.00")]), prefix=B)
    # an invoice with payments cannot be voided
    r = nora.post(f"/invoices/{inv['id']}/void", dict(date=today().isoformat(), reason="mistake"), prefix=B)
    assert r.status_code == 409
    # a credit cannot exceed the invoice
    assert nora.post("/credit-notes", dict(invoice_id=inv["id"], date=today().isoformat(), reason="too much", lines=[line("Credit", "1000.01")]), prefix=B).status_code == 409
    cn = nora.ok("/credit-notes", dict(invoice_id=inv["id"], date=today().isoformat(), reason="Scope reduced", lines=[line("Scope reduction", "250.00")]), prefix=B)
    assert cn["applied"] == "0.00" and cn["unapplied"] == "250.00"     # invoice already paid: credit stays with the customer
    t = ledger_totals(admin_db)
    assert t["4000"] == D("-750.00") and t["1100"] == D("-250.00")
    nora.ok(f"/credit-notes/{cn['id']}/refund", dict(date=today().isoformat(), amount="250.00", cash_account_id=bank_id(ids)), prefix=B)
    t = ledger_totals(admin_db)
    assert (t["1010"], t["1100"], t["4000"]) == (D("750.00"), 0, D("-750.00"))
    assert nora.post(f"/credit-notes/{cn['id']}/refund", dict(date=today().isoformat(), amount="1.00", cash_account_id=bank_id(ids)), prefix=B).status_code == 409
    # a clean invoice can be voided and the books return to zero
    inv2 = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="Oops", lines=[line("Oops", "90.00")]), prefix=B)
    nora.ok(f"/invoices/{inv2['id']}/issue", {}, prefix=B)
    nora.ok(f"/invoices/{inv2['id']}/void", dict(date=today().isoformat(), reason="Wrong client"), prefix=B)
    assert nora.data(f"/documents/{inv2['id']}", prefix=B)["status"] == "void"
    t = ledger_totals(admin_db)
    assert t["4000"] == D("-750.00")
    # credit applied to a different invoice
    inv3 = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="Next", lines=[line("Next", "300.00")]), prefix=B)
    nora.ok(f"/invoices/{inv3['id']}/issue", {}, prefix=B)
    cn2 = nora.ok("/credit-notes", dict(invoice_id=inv["id"], date=today().isoformat(), reason="Goodwill", lines=[line("Goodwill", "100.00")]), prefix=B)
    nora.ok(f"/credit-notes/{cn2['id']}/apply", dict(invoice_id=inv3["id"], amount="100.00", date=today().isoformat()), prefix=B)
    assert nora.data(f"/documents/{inv3['id']}", prefix=B)["balance"] == "200.00"


def test_payment_reversal_restores_invoice(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="W", lines=[line("W", "400.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    pay = nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="400.00", cash_account_id=bank_id(ids),
                                    allocations=[dict(document_id=inv["id"], amount="400.00")]), prefix=B)
    assert nora.data(f"/documents/{inv['id']}", prefix=B)["state"] == "paid"
    # billing postings cannot be reversed behind the document's back from the Finance page
    event_id = nora.data(f"/documents/{inv['id']}", prefix=B)["event_id"]
    assert nora.post(f"/events/{event_id}/reverse", dict(date=today().isoformat(), reason="direct"), key=None).status_code == 409
    nora.ok(f"/payments/{pay['id']}/reverse", dict(date=today().isoformat(), reason="Bounced"), prefix=B)
    assert nora.data(f"/documents/{inv['id']}", prefix=B)["state"] == "issued"
    assert nora.data(f"/documents/{pay['receipt_id']}", prefix=B)["status"] == "void"


def test_permissions_and_authentication(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    body = dict(client_id=client_id, inv_type="milestone", lines=[line("W", "10.00")])
    assert amir.post("/invoices", body, prefix=B).status_code == 403
    inv = nora.ok("/invoices", body, prefix=B)
    assert amir.post(f"/invoices/{inv['id']}/issue", {}, prefix=B).status_code == 403
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    pay = dict(client_id=client_id, date=today().isoformat(), amount="10.00", cash_account_id=bank_id(ids), allocations=[dict(document_id=inv["id"], amount="10.00")])
    assert amir.post("/payments", pay, prefix=B).status_code == 403
    assert amir.post("/credit-notes", dict(invoice_id=inv["id"], date=today().isoformat(), reason="not allowed", lines=[line("c", "1.00")]), prefix=B).status_code == 403
    assert amir.c.put(f"{B}/profile", json={}, headers=amir.h).status_code in (403, 422)
    # other founders read everything
    assert amir.data(f"/documents/{inv['id']}", prefix=B)["number"]
    assert amir.c.get(f"{B}/documents/{inv['id']}/pdf").status_code == 200
    # anonymous callers get nothing
    from fastapi.testclient import TestClient
    from backend.main import app

    anon = TestClient(app, base_url=ORIGIN)
    assert anon.get(f"{B}/documents").status_code in (401, 403)
    assert anon.post(f"{B}/payments", json=pay, headers={"origin": ORIGIN}).status_code in (401, 403)
    # writes without an idempotency key or a CSRF token are refused
    assert nora.c.post(f"{B}/quotations", json=dict(client_id=client_id, lines=[line("x", "1.00")]), headers=nora.h).status_code == 422
    assert nora.c.post(f"{B}/quotations", json=dict(client_id=client_id, lines=[line("x", "1.00")]), headers={"origin": ORIGIN, "Idempotency-Key": str(uuid4())}).status_code in (401, 403)
    # floats and unknown fields are rejected
    assert nora.post("/quotations", dict(client_id=client_id, lines=[dict(title="x", rate=1.5)]), prefix=B).status_code == 422
    assert nora.post("/quotations", dict(client_id=client_id, lines=[line("x", "1.00")], total="9.00"), prefix=B).status_code == 422


def test_duplicate_and_concurrent_payments(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", lines=[line("W", "100.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    body = dict(client_id=client_id, date=today().isoformat(), amount="100.00", cash_account_id=bank_id(ids), reference="REF-77",
                allocations=[dict(document_id=inv["id"], amount="100.00")])
    key = str(uuid4())
    first = nora.post("/payments", body, key=key, prefix=B)
    replay = nora.post("/payments", body, key=key, prefix=B)
    assert first.status_code == replay.status_code == 201 and first.json() == replay.json()
    # same business reference under a new key is a duplicate
    assert nora.post("/payments", body, prefix=B).status_code == 409
    # concurrent full payments of a fresh invoice: exactly one wins
    inv2 = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", lines=[line("W2", "200.00")]), prefix=B)
    nora.ok(f"/invoices/{inv2['id']}/issue", {}, prefix=B)
    body2 = lambda ref: dict(client_id=client_id, date=today().isoformat(), amount="200.00", cash_account_id=bank_id(ids), reference=ref,
                             allocations=[dict(document_id=inv2["id"], amount="200.00")])
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda n: nora.post("/payments", body2(f"CC-{n}"), prefix=B).status_code, range(4)))
    assert sorted(codes) == [201, 409, 409, 409]
    t = ledger_totals(admin_db)
    assert t["1010"] == D("300.00") and t["1100"] == 0
    # concurrent issue of one draft posts once
    inv3 = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", lines=[line("W3", "50.00")]), prefix=B)
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda n: nora.post(f"/invoices/{inv3['id']}/issue", {}, prefix=B).status_code, range(4)))
    assert sorted(codes) == [201, 409, 409, 409]
    assert ledger_totals(admin_db)["4000"] == D("-350.00")


def test_closed_period_blocks_documents(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    old = (today().replace(day=1) - timedelta(days=40)).isoformat()
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", lines=[line("Old work", "100.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", dict(date=old), prefix=B)
    first = nora.data("/periods")[0]
    nora.ok(f"/periods/{first['id']}/close", None, status=200)
    late = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", lines=[line("Late", "70.00")]), prefix=B)
    assert nora.post(f"/invoices/{late['id']}/issue", dict(date=first["start_date"]), prefix=B).status_code == 409
    assert nora.post("/payments", dict(client_id=client_id, date=first["start_date"], amount="10.00", cash_account_id=bank_id(ids)), prefix=B).status_code == 409
    # voiding an old invoice must be dated in an open period
    ok = nora.post(f"/invoices/{inv['id']}/void", dict(date=today().isoformat(), reason="Wrong"), prefix=B)
    assert ok.status_code == 201


def test_issued_documents_are_immutable_and_snapshot_is_frozen(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    p = nora.data("/profile", prefix=B)
    put = lambda **kw: nora.c.put(f"{B}/profile", json={**{k: v for k, v in p.items() if k not in ("warnings", "updated_at", "id", "updated_by")}, **kw}, headers=nora.h)
    assert put(bank_name="First Test Bank", bank_iban="AE000000000000000000001").status_code == 200
    qid = issued_quote(nora, client_id)
    html = nora.c.get(f"{B}/documents/{qid}/preview.html").text
    assert "First Test Bank" in html and "Draft" not in html.split("<title>")[1].split("</title>")[0]
    p = nora.data("/profile", prefix=B)
    assert put(bank_name="Second Test Bank", version=p["version"]).status_code == 200
    # history keeps the bank details printed when it was issued
    html2 = nora.c.get(f"{B}/documents/{qid}/preview.html").text
    assert "First Test Bank" in html2 and "Second Test Bank" not in html2
    newer = nora.ok("/quotations", quote_body(client_id), prefix=B)["id"]
    assert "Second Test Bank" in nora.c.get(f"{B}/documents/{newer}/preview.html").text
    # database triggers refuse tampering even for the migration account
    with admin_db.connect() as db:
        for sql in (
            f"UPDATE documents SET total = 1 WHERE id = {qid}",
            f"UPDATE documents SET number = 'X' WHERE id = {qid}",
            f"UPDATE documents SET snapshot = '{{}}' WHERE id = {qid}",
            f"UPDATE document_lines SET rate = 1 WHERE document_id = {qid}",
            f"DELETE FROM document_lines WHERE document_id = {qid}",
            f"DELETE FROM documents WHERE id = {qid}",
        ):
            with pytest.raises(Exception, match="immutable|cannot be deleted"):
                db.execute(text(sql))
                db.commit()
            db.rollback()
    # stale versions and edits to drafts
    d = nora.data(f"/documents/{newer}", prefix=B)
    r = nora.c.put(f"{B}/quotations/{newer}", json=quote_body(client_id, version=d["version"] + 5), headers=nora.h)
    assert r.status_code == 409
    r = nora.c.put(f"{B}/quotations/{newer}", json=quote_body(client_id, title="Edited", version=d["version"]), headers=nora.h)
    assert r.status_code == 200 and nora.data(f"/documents/{newer}", prefix=B)["title"] == "Edited"
    assert amir.c.put(f"{B}/quotations/{newer}", json=quote_body(client_id, version=d["version"] + 1), headers=amir.h).status_code in (403, 409)
    nora.c.delete(f"{B}/documents/{newer}", headers={**nora.h, "Idempotency-Key": str(uuid4())})
    assert all(i["id"] != newer for i in nora.data("/documents?kind=quotation", prefix=B)["items"])


def test_pdf_and_long_documents(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    long_lines = [line(f"Service {n}", "10.00", description=("Detailed description " * 40).strip()) for n in range(1, 25)]
    qid = nora.ok("/quotations", dict(client_id=client_id, title="Long", lines=long_lines, notes="Note line"), prefix=B)["id"]
    nora.ok(f"/quotations/{qid}/issue", {}, prefix=B)
    r = nora.c.get(f"{B}/documents/{qid}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert r.content.count(b"/Type /Page") + r.content.count(b"/Type/Page") >= 3
    again = nora.c.get(f"{B}/documents/{qid}/pdf")
    assert again.content == r.content          # the first rendering is kept as the original
    assert nora.c.get(f"{B}/documents/999999/pdf").status_code == 404
    # live preview of an unsaved draft
    prev = nora.c.post(f"{B}/preview/quotation", json=quote_body(client_id), headers=nora.h)
    assert prev.status_code == 200 and "DRAFT" in prev.text and "2,083.00" in prev.text
    # markup in user text is escaped
    xss = nora.ok("/quotations", dict(client_id=client_id, lines=[line("<script>alert(1)</script>", "1.00")]), prefix=B)["id"]
    assert "<script>alert" not in nora.c.get(f"{B}/documents/{xss}/preview.html").text
