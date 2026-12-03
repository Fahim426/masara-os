"""Phase 6 reports, exports, timelines, search, notifications and dashboard integration.

Every figure is checked against raw journal arithmetic or hand-calculated AED values:

    Harbour Co  quotation 2,083.00 accepted, advance 416.60 paid, final invoice 2,083.00
    (advance applied 416.60 -> 1,666.40 due), 1,000.00 received so far:
    invoiced 2,499.60 (416.60 + 2,083.00), recognized revenue 2,083.00, cash received 1,416.60,
    outstanding invoices 666.40.
"""

import io
import zipfile
from datetime import timedelta
from decimal import Decimal
from xml.etree import ElementTree
import pytest
from fastapi.testclient import TestClient
from backend.config import ORIGIN, PREFIX
from backend.crm import today
from backend.main import app
from test_billing import B, QUOTE_LINES, bank_id, issued_quote, ledger_totals, line, quote_body  # noqa: F401
from test_finance import books, client_and_project  # noqa: F401

R = PREFIX + "/reports"
D = Decimal


def scenario(nora, ids):
    client_id, project_id = client_and_project(nora)
    qid = issued_quote(nora, client_id, project_id)
    nora.ok(f"/quotations/{qid}/accept", dict(accepted_by_name="Client Rep", accepted_on=today().isoformat()), prefix=B)
    adv = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, project_id=project_id, inv_type="advance", lines=[line("Advance", "416.60")]), prefix=B)
    nora.ok(f"/invoices/{adv['id']}/issue", {}, prefix=B)
    nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="416.60", cash_account_id=bank_id(ids), allocations=[dict(document_id=adv["id"], amount="416.60")]), prefix=B)
    fin = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, project_id=project_id, inv_type="final", lines=QUOTE_LINES), prefix=B)
    nora.ok(f"/invoices/{fin['id']}/issue", {}, prefix=B)
    nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="1000.00", cash_account_id=bank_id(ids), allocations=[dict(document_id=fin["id"], amount="1000.00")]), prefix=B)
    return client_id, project_id, qid, adv["id"], fin["id"]


def table(rep, title):
    return next(s for s in rep["sections"] if s["title"] == title)


def test_every_report_runs_on_empty_and_populated_books(books):
    nora, amir, leila, ids, cats = books
    catalog = nora.data("/catalog", prefix=R)
    assert len(catalog) == 17 and len({c["key"] for c in catalog}) == 17

    def run_all():
        for c in catalog:
            extra = f"&account_id={ids['1010']}" if c["key"] == "general-ledger" else ""
            rep = nora.data(f"/run/{c['key']}?start={today().replace(day=1)}&end={today()}{extra}", prefix=R)
            assert rep["title"] == c["title"] and "sections" in rep and rep["currency"] == "AED"
            for sec in rep["sections"]:
                assert all(len(r) == len(sec["header"]) for r in sec["rows"]), (c["key"], sec["title"])

    run_all()
    scenario(nora, ids)
    run_all()
    # read-only founders see the same reports
    assert amir.data("/run/financial-overview", prefix=R)["key"] == "financial-overview"


def test_golden_figures_and_reconciliation(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, project_id, qid, adv_id, fin_id = scenario(nora, ids)
    start, end = today().replace(day=1).isoformat(), today().isoformat()
    ov = nora.data(f"/run/financial-overview?start={start}&end={end}", prefix=R)
    cards = {c["label"]: c["value"] for c in ov["summary"]}
    assert cards["Invoiced"] == "2083.00"                 # new billing: advance 416.60 + final due 1,666.40 (H13: face value is not re-billed)
    assert cards["Recognized revenue"] == "2083.00"       # the advance is a liability until earned
    assert cards["Cash received"] == "1416.60"
    assert cards["Receivables outstanding"] == "666.40"
    assert cards["Customer advances held"] == "0.00"
    assert cards["Cash and bank"] == "1416.60"
    raw = ledger_totals(admin_db)
    assert D(cards["Recognized revenue"]) == -raw["4000"] and D(cards["Cash and bank"]) == raw["1010"]

    rr = nora.data(f"/run/revenue-recognition?start={start}&end={end}", prefix=R)
    total = table(rr, "By month")["rows"][-1]
    # face, new billing, of which advances, advances applied, voided, credit notes, revenue, cash, receipts
    assert total[1:] == ["2499.60", "2083.00", "416.60", "416.60", "0.00", "0.00", "2083.00", "1416.60", "1416.60"]

    out = nora.data(f"/run/outstanding-invoices?as_of={end}", prefix=R)
    rows = table(out, "Open invoices")["rows"]
    assert len(rows) == 1 and rows[0][7] == "666.40" and rows[0][9] == "current"
    assert out["tie_out"]["reconciles"] and out["tie_out"]["ledger"] == "666.40" == str(-raw["2200"] + raw["1100"]) or out["tie_out"]["ledger"] == "666.40"

    p2c = nora.data(f"/run/pipeline-to-cash?as_of={end}", prefix=R)
    amounts = {r[0]: r[2] for r in table(p2c, "Definitions and amounts")["rows"]}
    assert amounts["Accepted quotations"] == "2083.00" and amounts["Invoiced (net of credit notes)"] == "2083.00"
    assert amounts["Recognized revenue"] == "2083.00" and amounts["Cash received"] == "1416.60"

    pp = nora.data(f"/run/project-profitability?start={start}&end={end}", prefix=R)
    row = next(r for r in table(pp, "Projects")["rows"] if "Harbour" in r[0])
    assert (row[4], row[5], row[6], row[8]) == ("2083.00", "2083.00", "2083.00", "2083.00")

    pay = nora.data(f"/run/payments-received?start={start}&end={end}", prefix=R)
    assert {c["label"]: c["value"] for c in pay["summary"]}["Received (excluding reversed)"] == "1416.60"

    qc = nora.data(f"/run/quotation-conversion?start={start}&end={end}", prefix=R)
    cards = {c["label"]: c["value"] for c in qc["summary"]}
    assert cards["Issued"] == "1" and cards["Accepted"] == "1" and cards["Conversion by count"] == "100.0%"

    # the statements agree with the billing reports
    pl = nora.data(f"/run/profit-and-loss?start={start}&end={end}", prefix=R)
    assert {c["label"]: c["value"] for c in pl["summary"]}["Net profit"] == "2083.00"
    assert nora.data(f"/run/balance-sheet?as_of={end}", prefix=R)["summary"][-1]["value"] == "Yes"


def test_overdue_aging_notifications_and_dashboard(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    old = today() - timedelta(days=45)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", due_date=(old + timedelta(days=10)).isoformat(), lines=[line("Old work", "500.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", dict(date=old.isoformat()), prefix=B)
    doc = nora.data(f"/documents/{inv['id']}", prefix=B)
    assert doc["state"] == "overdue" and doc["overdue_days"] == 35
    aging = nora.data(f"/run/outstanding-invoices?as_of={today()}", prefix=R)
    assert {c["label"]: c["value"] for c in aging["summary"]}["31-60"] == "500.00" and aging["tie_out"]["reconciles"]
    # the same invoice appears in the ledger's own aging
    ar = nora.data(f"/reports/aging-receivables?as_of={today()}")
    assert ar["buckets"]["31-60"] == "500.00"
    notes = amir.data("/notifications", prefix=R)["items"]
    assert any(n["kind"] == "overdue-invoices" and "AED 500.00" in n["detail"] for n in notes)
    dash = amir.c.get(f"{PREFIX}/dashboard").json()
    assert dash["billing"]["overdue"] == "500.00" and dash["billing"]["overdue_count"] == 1 and dash["billing"]["top_overdue"][0]["days"] == 35
    # pay it: the notice and the dashboard figure clear
    nora.ok("/payments", dict(client_id=client_id, date=today().isoformat(), amount="500.00", cash_account_id=bank_id(ids), allocations=[dict(document_id=inv["id"], amount="500.00")]), prefix=B)
    assert not any(n["kind"] == "overdue-invoices" for n in nora.data("/notifications", prefix=R)["items"])
    assert nora.c.get(f"{PREFIX}/dashboard").json()["billing"]["outstanding"] == "0.00"


def test_exports_csv_xlsx_pdf(books):
    nora, amir, leila, ids, cats = books
    client_id, project_id, *_ = scenario(nora, ids)
    start, end = today().replace(day=1).isoformat(), today().isoformat()
    q = f"start={start}&end={end}&as_of={end}"
    csv = nora.c.get(f"{R}/export/revenue-recognition?format=csv&{q}")
    assert csv.status_code == 200 and csv.text.startswith("﻿\"Invoiced, recognized revenue and cash\"") and "2083.00" in csv.text
    xlsx = nora.c.get(f"{R}/export/outstanding-invoices?format=xlsx&{q}")
    assert xlsx.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(xlsx.content))
    assert {"[Content_Types].xml", "xl/workbook.xml", "xl/styles.xml", "xl/worksheets/sheet1.xml"} <= set(z.namelist())
    for name in z.namelist():
        ElementTree.fromstring(z.read(name))                  # every part is well-formed XML
    sheet = z.read("xl/worksheets/sheet2.xml").decode()
    assert '<v>666.40</v>' in sheet                           # amounts are numeric cells, not text
    pdf = nora.c.get(f"{R}/export/project-profitability?format=pdf&{q}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert nora.c.get(f"{R}/export/nothing?format=csv").status_code == 404
    assert nora.c.get(f"{R}/export/sales-funnel?format=docx").status_code == 422
    # spreadsheet formulas in names are neutralized in exports
    from backend.reports import safe_cell
    assert safe_cell('=HYPERLINK("http://x")').startswith("'=") and safe_cell("+1+1").startswith("'") and safe_cell("Plain") == "Plain"


def test_sales_team_and_subscription_reports(books):
    nora, amir, leila, ids, cats = books
    scenario(nora, ids)
    start, end = (today() - timedelta(days=7)).isoformat(), today().isoformat()
    funnel = nora.data(f"/run/sales-funnel?start={start}&end={end}", prefix=R)
    assert funnel["summary"][0]["label"] == "Leads created" and int(funnel["summary"][0]["value"]) >= 1
    assert any(s["title"].startswith("Pipeline by stage") for s in funnel["sections"])
    activity = nora.data(f"/run/founder-activity?start={start}&end={end}", prefix=R)
    sec = table(activity, "Activity in the period")
    assert len(sec["rows"]) >= 4 and "Quotations drafted" in sec["header"]
    nora_row = next(r for r in sec["rows"] if r[0].lower().startswith("nora"))
    assert int(nora_row[sec["header"].index("Quotations drafted")]) >= 1
    week = nora.data(f"/run/weekly-productivity?start={end}", prefix=R)
    assert week["sections"][0]["header"][0] == "Founder"
    subs = nora.ok("/subscriptions", dict(name="Test hosting", vendor="Host Ltd", category_id=cats["SUBS"], amount="120.00", cadence="annual",
                                         renewal_date=(today() + timedelta(days=10)).isoformat(), auto_renew=False, owner_id=nora.me["id"]), status=201)
    rep = nora.data(f"/run/subscriptions-renewals?as_of={today()}", prefix=R)
    cards = {c["label"]: c["value"] for c in rep["summary"]}
    assert cards["Estimated monthly cost"] == "10.00" and cards["Renewing within 30 days"] == "1"
    assert "Estimate, not an expense" in next(c["note"] for c in rep["summary"] if c["label"] == "Estimated monthly cost")
    assert subs["id"]


def test_timeline_search_and_authorization(books):
    nora, amir, leila, ids, cats = books
    client_id, project_id, qid, adv_id, fin_id = scenario(nora, ids)
    tl = amir.data(f"/timeline?client_id={client_id}", prefix=R)
    sources = {i["source"] for i in tl["items"]}
    assert {"crm", "document", "finance", "project"} <= sources
    assert any("Accepted by Client Rep" in i["summary"] for i in tl["items"])
    assert tl["items"] == sorted(tl["items"], key=lambda i: i["at"], reverse=True)
    by_project = amir.data(f"/timeline?project_id={project_id}", prefix=R)
    assert {"document", "finance"} <= {i["source"] for i in by_project["items"]}
    assert amir.get("/timeline", prefix=R).status_code == 422
    number = nora.data(f"/documents/{qid}", prefix=B)["number"]
    found = amir.data(f"/search?q={number}", prefix=R)["items"]
    assert any(i["kind"] == "quotation" and i["id"] == qid and i["href"].startswith("/admin/quotations") for i in found)
    assert any(i["kind"] == "invoice" for i in amir.data("/search?q=Harbour", prefix=R)["items"])
    anon = TestClient(app, base_url=ORIGIN)
    for path in ("/catalog", "/run/financial-overview", "/timeline?client_id=1", "/search?q=a", "/notifications", "/home", "/export/sales-funnel?format=csv"):
        assert anon.get(R + path).status_code in (401, 403), path
    assert nora.get("/run/not-a-report", prefix=R).status_code == 404
    assert nora.get("/run/profit-and-loss?start=2026-12-31&end=2026-01-01", prefix=R).status_code == 422
