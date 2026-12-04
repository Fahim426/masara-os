"""Rule-level regressions for the independent verification (docs/FINAL_VERIFICATION_REPORT.md).

Each test exercises the business rule or security boundary itself, including the counterexample
the verifier used, edge cases, reversals and interactions between modules.
"""

import hashlib
import json
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text, update
from sqlalchemy.exc import DBAPIError

from backend.config import DOCUMENTS, ORIGIN, PREFIX, AuthSession, db_url
from backend.crm import today
from backend.schema import sessions, users
from backend.security import COOKIE, DEVICE, digest, now, recovery_digest, seal_secret, totp
from conftest import admin_db, client, accounts, sign_in  # noqa: F401
from test_finance import F, Founder, books, build_golden, client_and_project, cover_statement  # noqa: F401
from test_phase7 import B, accepted_quote, line, owed, personal_claim

D = Decimal
R = PREFIX + "/reports"


def doc(f, i):
    return f.data(f"/documents/{i}", prefix=B)


def put_invoice(f, i, body):
    r = f.c.put(B + f"/invoices/{i}", json={**body, "version": doc(f, i)["version"]}, headers=f.h)
    assert r.status_code == 200, r.text
    return r.json()


def family_billing(engine, qid):
    with engine.connect() as db:
        return db.scalar(text("SELECT COALESCE(SUM(amount_due),0) FROM documents WHERE parent_id=:q AND kind='invoice' AND status='issued'"), {"q": qid})


def control(engine, code, cp=None):
    with engine.connect() as db:
        return db.scalar(text(
            "SELECT COALESCE(SUM(l.credit-l.debit),0) FROM journal_lines l JOIN accounts a ON a.id=l.account_id "
            "WHERE a.code=:c" + (" AND l.counterparty_id=:p" if cp else "")), {"c": code, "p": cp})


def invoice(f, client_id, qid, kind, amount, **extra):
    return f.ok("/invoices", dict(client_id=client_id, parent_id=qid, inv_type=kind, title=kind.title(), lines=[line(kind, amount)], **extra), prefix=B)


# ---------- R01: a quotation's billing never exceeds its accepted total ----------


def test_stale_final_draft_cannot_exceed_the_quotation(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    qid = accepted_quote(nora, client_id, "1000.00")
    final = invoice(nora, client_id, qid, "final", "1000.00")  # drafted before any advance existed
    adv = invoice(nora, client_id, qid, "advance", "300.00")
    nora.ok(f"/invoices/{adv['id']}/issue", {}, prefix=B)
    stale = nora.post(f"/invoices/{final['id']}/issue", {}, prefix=B)
    assert stale.status_code == 409 and "changed since the draft" in stale.json()["detail"]
    # Re-saving recomputes; even an explicit request for no advance applies the quotation's own advance.
    put_invoice(nora, final["id"], dict(client_id=client_id, parent_id=qid, inv_type="final", title="Final", lines=[line("final", "1000.00")], advance_apply="0.00"))
    assert doc(nora, final["id"])["advance_applied"] == "300.00"
    assert nora.ok(f"/invoices/{final['id']}/issue", {}, prefix=B)["amount_due"] == "700.00"
    assert family_billing(admin_db, qid) == D("1000.00")
    assert control(admin_db, "4000") == D("1000.00") and control(admin_db, "2200") == D("0.00")


def test_advance_milestone_void_and_final_stay_within_the_total(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    qid = accepted_quote(nora, client_id, "1000.00")
    nora.ok(f"/invoices/{invoice(nora, client_id, qid, 'advance', '300.00')['id']}/issue", {}, prefix=B)
    m = invoice(nora, client_id, qid, "milestone", "400.00", advance_apply="100.00")
    assert nora.ok(f"/invoices/{m['id']}/issue", {}, prefix=B)["amount_due"] == "300.00"
    assert nora.data(f"/plan/{qid}", prefix=B)["advance_unapplied"] == "200.00"
    # Voiding the milestone gives its applied advance back to the quotation (compensated allocation).
    nora.ok(f"/invoices/{m['id']}/void", {"date": today().isoformat(), "reason": "Scope moved to final"}, prefix=B)
    assert nora.data(f"/plan/{qid}", prefix=B)["advance_unapplied"] == "300.00"
    final = invoice(nora, client_id, qid, "final", "1000.00")
    assert nora.ok(f"/invoices/{final['id']}/issue", {}, prefix=B)["amount_due"] == "700.00"
    assert family_billing(admin_db, qid) == D("1000.00")
    # A second quotation's advance is not consumed by the first quotation's invoices.
    q2 = accepted_quote(nora, client_id, "500.00")
    nora.ok(f"/invoices/{invoice(nora, client_id, q2, 'advance', '200.00')['id']}/issue", {}, prefix=B)
    q3 = accepted_quote(nora, client_id, "400.00")
    f3 = invoice(nora, client_id, q3, "final", "400.00")
    assert doc(nora, f3["id"])["advance_applied"] == "0.00"
    over = nora.post("/invoices", dict(client_id=client_id, parent_id=q3, inv_type="milestone", title="M", lines=[line("m", "100.00")], advance_apply="50.00"), prefix=B)
    assert over.status_code == 409  # nothing unreserved to apply
    assert control(admin_db, "2200") == D("200.00")


# ---------- R02: each advance is its own open item ----------


def test_advance_credits_and_recognition_use_only_their_own_funded_items(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    t, bank = today(), ids["1010"]
    qid = accepted_quote(nora, client_id, "100.00")
    adv = invoice(nora, client_id, qid, "advance", "100.00")
    nora.ok(f"/invoices/{adv['id']}/issue", {}, prefix=B)
    cp = doc(nora, adv["id"])["counterparty_id"]
    final = invoice(nora, client_id, qid, "final", "100.00")
    assert nora.ok(f"/invoices/{final['id']}/issue", {}, prefix=B)["amount_due"] == "0.00"  # fully earned
    deposit = nora.ok("/payments", dict(client_id=client_id, date=t.isoformat(), amount="80.00", cash_account_id=bank, reference="DEP-80"), prefix=B)
    # Verifier's counterexample: crediting the earned advance must not consume the later deposit.
    cn = nora.post("/credit-notes", dict(invoice_id=adv["id"], date=t.isoformat(), reason="Refund advance", lines=[line("Advance", "80.00")]), prefix=B)
    assert cn.status_code == 409 and "unearned" in cn.json()["detail"]
    # Recognition cannot predate the funding it consumes.
    early = nora.post("/transactions/advance-recognition", dict(date=(t - timedelta(days=1)).isoformat(), counterparty_id=cp, amount="45.00"))
    assert early.status_code == 409
    # A quotation's advance invoice is earned through that quotation, not by a finance recognition.
    q2 = accepted_quote(nora, client_id, "200.00")
    nora.ok(f"/invoices/{invoice(nora, client_id, q2, 'advance', '200.00')['id']}/issue", {}, prefix=B)
    assert nora.post("/transactions/advance-recognition", dict(date=t.isoformat(), counterparty_id=cp, amount="81.00")).status_code == 409
    rec = nora.ok("/transactions/advance-recognition", dict(date=t.isoformat(), counterparty_id=cp, amount="80.00"))
    assert control(admin_db, "2200", cp) == D("200.00")
    # Reversals respect consumption: the consumed deposit cannot be reversed before its recognition.
    blocked = nora.post(f"/payments/{deposit['id']}/reverse", {"date": t.isoformat(), "reason": "Bounced"}, prefix=B)
    assert blocked.status_code == 409 and "Reverse those first" in blocked.json()["detail"]
    nora.ok(f"/events/{rec['id']}/reverse", {"date": t.isoformat(), "reason": "Not yet earned"})
    nora.ok(f"/payments/{deposit['id']}/reverse", {"date": t.isoformat(), "reason": "Bounced"}, prefix=B)
    assert control(admin_db, "2200", cp) == D("200.00")
    with admin_db.connect() as db:  # every advance debit is allocated to specific advance credits
        open_debits = db.scalar(text(
            "SELECT COUNT(*) FROM journal_lines l JOIN accounts a ON a.id=l.account_id WHERE a.control='advance' AND l.debit>0 AND "
            "l.debit > (SELECT COALESCE(SUM(IF(s.reverses IS NULL, s.amount, -s.amount)),0) FROM settlements s WHERE s.debit_line=l.id)"))
    assert open_debits == 0


# ---------- R21: one bank movement is recorded once across routes ----------


def test_the_same_bank_movement_is_refused_across_billing_and_finance(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    other, _ = client_and_project(nora)
    t, bank = today().isoformat(), ids["1010"]
    pay = nora.ok("/payments", dict(client_id=client_id, date=t, amount="45.00", cash_account_id=bank, reference="BANK-777"), prefix=B)
    for treatment in ("advance", "received"):
        dup = nora.post("/transactions/income", dict(date=t, amount="45.00", description="Customer deposit", client_id=client_id,
                                                      treatment=treatment, cash_account_id=bank, reference=" bank-777 "))
        assert dup.status_code == 409 and "already recorded" in dup.json()["detail"], dup.text
    # Different reference, a different customer without references, or a transfer are separate movements.
    nora.ok("/transactions/income", dict(date=t, amount="45.00", description="Other deposit", client_id=client_id, treatment="advance", cash_account_id=bank, reference="BANK-778"))
    nora.ok("/payments", dict(client_id=other, date=t, amount="45.00", cash_account_id=bank), prefix=B)
    assert nora.post("/payments", dict(client_id=other, date=t, amount="45.00", cash_account_id=bank), prefix=B).status_code == 409
    nora.ok("/transactions/transfer", dict(date=t, from_account_id=bank, to_account_id=ids["1000"], amount="45.00", reference="BANK-777"))
    # Reversing the first record frees its bank movement.
    nora.ok(f"/payments/{pay['id']}/reverse", {"date": t, "reason": "Recorded in Finance instead"}, prefix=B)
    nora.ok("/transactions/income", dict(date=t, amount="45.00", description="Customer deposit", client_id=client_id, treatment="advance", cash_account_id=bank, reference="BANK-777"))


# ---------- R22: closes need statement coverage; statements cannot reach into a closed period ----------


def test_statements_cannot_start_inside_a_closed_period(books):
    nora, amir, leila, ids, cats = books
    build_golden(nora, amir, ids, cats)
    sept = next(p for p in nora.data("/periods") if p["start_date"] == "2026-09-01")
    cover_statement(nora, ids["1010"], "2026-09-01", "2026-09-30", "SEP", "50000.00")
    nora.ok(f"/periods/{sept['id']}/close", {}, status=200)
    spanning = nora.post("/statements", {"account_id": ids["1010"], "reference": "SPAN", "start_date": "2026-09-25", "end_date": "2026-10-05",
                                         "opening": "50000.00", "closing": "50000.00", "lines": []})
    assert spanning.status_code == 409 and "closed" in spanning.json()["detail"]


# ---------- R34: a project's client and its documents stay consistent ----------


def test_project_client_cannot_move_under_issued_documents(books):
    nora, amir, leila, ids, cats = books
    client_a, project = client_and_project(nora)
    client_b, _ = client_and_project(nora)
    P = PREFIX + "/projects"
    qid = nora.ok("/quotations", dict(client_id=client_a, project_id=project, title="Q", lines=[line("Work", "100.00")]), prefix=B)["id"]
    nora.ok(f"/quotations/{qid}/issue", {}, prefix=B)
    v = nora.data(f"/{project}", prefix=P)["version"]
    moved = nora.patch(f"/{project}", {"client_id": client_b, "version": v}, prefix=P)
    assert moved.status_code == 409
    # A project with only drafts may move; its old-client draft then cannot be issued.
    _, project2 = client_and_project(nora)
    owner = nora.data(f"/{project2}", prefix=P)
    q2 = nora.ok("/quotations", dict(client_id=owner["client_id"], project_id=project2, title="Q2", lines=[line("Work", "100.00")]), prefix=B)["id"]
    assert nora.patch(f"/{project2}", {"client_id": client_b, "version": owner["version"]}, prefix=P).status_code == 200
    assert nora.post(f"/quotations/{q2}/issue", {}, prefix=B).status_code == 422


# ---------- N01 and N02 ----------


def test_reimbursement_reversal_and_on_account_payment_share_one_balance(books):
    nora, amir, leila, ids, cats = books
    personal_claim(amir, nora, cats)
    uid, t, bank = amir.me["id"], today().isoformat(), ids["1010"]
    pay = dict(user_id=uid, date=t, cash_account_id=bank)
    first = nora.ok("/reimbursements", {**pay, "amount": "50.00", "reference": "RB-A"})
    nora.ok(f"/events/{first['id']}/reverse", {"date": t, "reason": "Paid to the wrong account"})
    status = owed(leila, uid)
    assert status["outstanding"] == "150.00" and status["reimbursed_to_date"] == "0.00"
    nora.ok("/transactions/payment", dict(date=t, cash_account_id=bank, counterparty_id=status["counterparty_id"], amount="100.00", reference="OA-1"))
    assert owed(leila, uid)["outstanding"] == "50.00"
    assert nora.post("/reimbursements", {**pay, "amount": "150.00", "reference": "RB-B"}).status_code == 422  # verifier's overpayment
    nora.ok("/reimbursements", {**pay, "amount": "50.00", "reference": "RB-C"})
    final = owed(leila, uid)
    assert final["outstanding"] == "0.00" and final["reimbursed_to_date"] == "150.00"


def test_transparency_counts_are_server_side_and_exclude_credit_notes(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="M", lines=[line("Work", "100.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    nora.ok("/credit-notes", dict(invoice_id=inv["id"], date=today().isoformat(), reason="Discount agreed", lines=[line("Discount", "10.00")]), prefix=B)
    alerts = amir.data("/alerts")
    assert "manual_journal" not in alerts["transparency_counts"]
    nora.ok("/transactions/journal", {"date": today().isoformat(), "description": "Capital", "reference": "CAP-T",
                                      "lines": [{"account_id": ids["1010"], "side": "debit", "amount": "5.00"}, {"account_id": ids["3000"], "side": "credit", "amount": "5.00"}]})
    alerts = amir.data("/alerts")
    assert alerts["transparency_counts"]["manual_journal"] == 1 and alerts["transparency_recent"] >= 1
    assert alerts["transparency_total"] == sum(alerts["transparency_counts"].values())


# ---------- R03, R23, R28, R29: reports ----------


def test_receipts_history_does_not_change_after_a_later_reversal(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    last_month = today().replace(day=1) - timedelta(days=3)
    pay = nora.ok("/payments", dict(client_id=client_id, date=last_month.isoformat(), amount="100.00", cash_account_id=ids["1010"], reference="HIST-1"), prefix=B)
    q = f"start={last_month.replace(day=1).isoformat()}&end={today().isoformat()}"
    before = nora.c.get(f"{R}/run/revenue-recognition?{q}").json()["sections"][0]["rows"]
    nora.ok(f"/payments/{pay['id']}/reverse", {"date": today().isoformat(), "reason": "Bounced"}, prefix=B)
    after = nora.c.get(f"{R}/run/revenue-recognition?{q}").json()["sections"][0]["rows"]
    assert after[0] == before[0] and after[0][-1] == "100.00"  # the earlier month is unchanged
    assert after[1][-1] == "-100.00"  # the reversal is reported in its own month
    report = nora.c.get(f"{R}/run/payments-received?start={last_month.replace(day=1).isoformat()}&end={last_month.isoformat()}").json()
    assert report["sections"][0]["rows"][0][-1] == "Posted"


def test_export_renders_the_previewed_snapshot(books):
    nora, amir, leila, ids, cats = books
    t = today().isoformat()
    nora.ok("/transactions/income", dict(date=t, amount="100.00", description="Consulting", treatment="received", cash_account_id=ids["1010"], reference="SNAP-1"))
    q = f"start={today().replace(day=1).isoformat()}&end={t}"
    preview = nora.c.get(f"{R}/run/financial-overview?{q}").json()
    nora.ok("/transactions/income", dict(date=t, amount="50.00", description="Consulting", treatment="received", cash_account_id=ids["1010"], reference="SNAP-2"))
    stored = nora.c.get(f"{R}/export/financial-overview?format=csv&{q}&snapshot={preview['snapshot']}")
    fresh = nora.c.get(f"{R}/export/financial-overview?format=csv&{q}")
    assert stored.status_code == fresh.status_code == 200
    assert "100.00" in stored.text and "150.00" not in stored.text and "150.00" in fresh.text
    assert nora.c.get(f"{R}/export/sales-funnel?format=csv&snapshot={preview['snapshot']}").status_code == 404


def test_subscription_expensed_excludes_the_prepaid_balance(books):
    nora, amir, leila, ids, cats = books
    sub = nora.ok("/subscriptions", dict(name="Design suite", category_id=cats["SUBS"], amount="1200.00", cadence="annual",
                                         renewal_date=today().isoformat(), owner_id=nora.me["id"]))
    req = amir.ok(f"/subscriptions/{sub['id']}/request-payment", {})
    nora.ok(f"/requests/{req['id']}/approve", {"version": 1}, status=200)
    nora.ok(f"/requests/{req['id']}/record", {"version": 2, "date": today().isoformat(), "treatment": "paid", "cash_account_id": ids["1010"],
                                               "prepaid_months": 12, "prepaid_start": today().replace(day=1).isoformat()})
    row = next(s for s in nora.data("/subscriptions")["items"] if s["id"] == sub["id"])
    assert D(row["paid_total"]) + D(row["prepaid_held"]) == D("1200.00") and D(row["prepaid_held"]) > 0


# ---------- R17, R33, R06: database boundaries ----------


def test_settlements_need_the_seat_holders_live_session_and_an_open_period(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="M", lines=[line("Work", "100.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    nora.ok("/credit-notes", dict(invoice_id=inv["id"], date=today().isoformat(), reason="Discount agreed", lines=[line("Discount", "10.00")]), prefix=B)
    runtime = create_engine(db_url())
    try:
        with runtime.connect() as db:
            lines = db.execute(text("SELECT l.id, l.debit FROM journal_lines l JOIN accounts a ON a.id=l.account_id WHERE a.control='receivable' ORDER BY l.id")).all()
            dl, cl = next(r.id for r in lines if r.debit > 0), next(r.id for r in lines if r.debit == 0)
            insert = text("INSERT INTO settlements(debit_line, credit_line, amount, effective_date, actor, created_at) VALUES (:d,:c,1,:t,:a,UTC_TIMESTAMP())")
            args = {"d": dl, "c": cl, "t": today(), "a": nora.me["id"]}
            for raw in (None, amir.c.cookies.get(COOKIE)):
                db.execute(text("SET @masara_session = :r"), {"r": raw})
                with pytest.raises(DBAPIError) as refused:
                    db.execute(insert, args)
                assert "signed-in finance founder" in str(refused.value.orig.args[1])
                db.rollback()
            db.execute(text("SET @masara_session = :r"), {"r": nora.c.cookies.get(COOKIE)})
            with pytest.raises(DBAPIError) as closed:
                db.execute(insert, {**args, "t": "2001-01-15"})
            assert "open financial period" in str(closed.value.orig.args[1])
            db.rollback()
            # The holder's own session binds the actor: another founder's id is refused even with it.
            with pytest.raises(DBAPIError):
                db.execute(insert, {**args, "a": amir.me["id"]})
            db.rollback()
            db.execute(text("SET @masara_session = NULL"))
    finally:
        runtime.dispose()


def test_issued_documents_follow_their_kind_lifecycle(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="Guarded", lines=[line("Work", "100.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    qid = nora.ok("/quotations", dict(client_id=client_id, title="Q", lines=[line("Work", "100.00")]), prefix=B)["id"]
    nora.ok(f"/quotations/{qid}/issue", {}, prefix=B)
    runtime = create_engine(db_url())
    try:
        for sql, i in (
            ("UPDATE documents SET status='void' WHERE id=:i", inv["id"]),  # no posted reversal
            ("UPDATE documents SET issued_by=2 WHERE id=:i", inv["id"]),
            ("UPDATE documents SET title='Edited', notes='x' WHERE id=:i", inv["id"]),
            ("UPDATE documents SET payment_id=99 WHERE id=:i", inv["id"]),
            ("UPDATE documents SET status='void' WHERE id=:i", qid),  # quotations are declined or superseded, never voided
            ("UPDATE documents SET accepted_by_name='Someone' WHERE id=:i", qid),
            ("UPDATE documents SET pdf_sha256=REPEAT('a',64) WHERE id=:i", inv["id"]),
        ):
            with pytest.raises(DBAPIError):
                with runtime.begin() as db:
                    db.execute(text(sql), {"i": i})
                    if "pdf_sha256" in sql:  # first value is allowed once; replacing it is not
                        db.execute(text("UPDATE documents SET pdf_sha256=REPEAT('b',64) WHERE id=:i"), {"i": i})
    finally:
        runtime.dispose()
    # The application path still works: a void with its reversal.
    nora.ok(f"/invoices/{inv['id']}/void", {"date": today().isoformat(), "reason": "Duplicate"}, prefix=B)


# ---------- R13: the authoritative PDF is never replaced ----------


def test_missing_pdf_is_not_silently_replaced(books, monkeypatch):
    import backend.docrender as docrender

    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="PDF", lines=[line("Work", "100.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    original, other = b"%PDF-1.7 original bytes %%EOF", b"%PDF-1.7 different bytes %%EOF"
    monkeypatch.setattr(docrender, "render_pdf", lambda page: original)
    assert nora.c.get(f"{B}/documents/{inv['id']}/pdf").content == original
    recorded = doc(nora, inv["id"])["pdf_sha256"]
    assert recorded == hashlib.sha256(original).hexdigest()
    (DOCUMENTS / f"{inv['id']}.pdf").unlink()
    monkeypatch.setattr(docrender, "render_pdf", lambda page: other)
    lost = nora.c.get(f"{B}/documents/{inv['id']}/pdf")
    assert lost.status_code == 409 and "Restore the original from backup" in lost.json()["detail"]
    assert doc(nora, inv["id"])["pdf_sha256"] == recorded
    monkeypatch.setattr(docrender, "render_pdf", lambda page: original)  # a faithful re-render is accepted
    assert nora.c.get(f"{B}/documents/{inv['id']}/pdf").content == original


# ---------- R05, R12: uploads ----------


def test_upload_target_is_authorized_before_any_byte_is_scanned(books, monkeypatch):
    import backend.crm_files as crm_files

    nora, amir, leila, ids, cats = books
    req = amir.ok("/requests", {"title": "Taxi", "amount": "20.00", "expense_date": today().isoformat(), "category_id": cats["TRAVEL"],
                                "paid_by": "claimant", "description": "Taxi to client", "receipt_note": "Photo", "submit": True})

    def never(path):
        raise AssertionError("scanned before authorization")

    monkeypatch.setattr(crm_files, "scan", never)
    for founder, path in ((leila, f"/requests/{req['id']}/files"), (amir, "/events/1/files")):
        r = founder.c.post(F + path, content=b"receipt", headers={**founder.h, "X-Filename": "receipt.txt"})
        assert r.status_code in (403, 404), r.text


def test_text_uploads_fail_closed_without_a_scanner(monkeypatch):
    import backend.crm_files as crm_files
    from backend.config import REQUIRED_PRODUCTION

    monkeypatch.setattr(crm_files, "scanner_command", lambda path: None)
    with pytest.raises(HTTPException) as refused:
        crm_files.validate("note.txt", b"plain text")
    assert refused.value.status_code == 503
    assert {"signing", "mfa_key", "origin"} <= set(REQUIRED_PRODUCTION)


# ---------- R24: production readiness gates every posting ----------


def test_production_postings_need_policy_and_cutover(books, admin_db, monkeypatch):
    import backend.config as config

    nora, amir, leila, ids, cats = books
    monkeypatch.setattr(config, "PRODUCTION", True)
    t, bank = today(), ids["1010"]
    body = dict(date=t.isoformat(), amount="10.00", description="Consulting", treatment="received", cash_account_id=bank, reference="GATE-1")
    assert nora.post("/transactions/income", body).status_code == 409
    from backend import main, readiness
    from backend.seed import FOUNDERS

    monkeypatch.setattr(main, "PRODUCTION", True)
    monkeypatch.setattr(readiness, "host_blockers", lambda: [])
    def database_gate():
        with admin_db.execution_options(isolation_level="READ COMMITTED").connect() as conn:
            conn.execute(text("CALL assert_books_ready('income',:day)"), {"day": t})

    with admin_db.connect() as db:
        original = db.execute(text("SELECT id,email,admin,mfa_enabled FROM users WHERE active=1 ORDER BY id")).mappings().all()
        profile = dict(db.execute(text("SELECT address,country,tax_policy_ref,cutover_date FROM company_profile WHERE id=1")).mappings().one())
    try:
        with admin_db.begin() as db:
            for row, (email, _, _) in zip(original, FOUNDERS, strict=True):
                db.execute(text("UPDATE users SET email=:e, admin=0,mfa_enabled=1 WHERE id=:i"), dict(e=email,i=row["id"]))
            db.execute(text("UPDATE users SET mfa_enabled=0 WHERE id=:i"), {"i": original[-1]["id"]})
        with pytest.raises(RuntimeError, match="MFA enrollment"):
            main.startup_check()
        monkeypatch.setattr(main, "ONBOARDING", True)
        main.startup_check()
        monkeypatch.setattr(main, "ONBOARDING", False)
        with admin_db.begin() as db:
            db.execute(text("UPDATE users SET mfa_enabled=1 WHERE id=:i"), {"i": original[-1]["id"]})
            db.execute(text("UPDATE company_profile SET address='Test address',country='AE', tax_policy_ref='Synthetic test memo', cutover_date=:d WHERE id=1"), {"d": t})
        early = nora.post("/transactions/income", {**body, "date": (t - timedelta(days=1)).isoformat()})
        assert early.status_code == 422
        opening = nora.ok("/transactions/opening", {"date": (t - timedelta(days=1)).isoformat(), "description": "Opening bank", "reference": "OPEN-1",
                                          "lines": [{"account_id": bank, "side": "debit", "amount": "5.00"}, {"account_id": ids["3000"], "side": "credit", "amount": "5.00"}]})
        assert nora.post("/transactions/income", body).status_code == 409
        review = dict(profile_version=nora.data("/profile", prefix=B)["version"], last_opening_change=opening["id"],
                      zero_opening=False, tax_treatment="no_vat_charged", evidence="Synthetic reconciliation")
        assert amir.post("/opening-review", review).status_code == 403
        assert nora.post("/opening-review", {**review, "zero_opening": True}).status_code == 409
        with pytest.raises(DBAPIError, match="not ready"):
            database_gate()
        nora.ok("/opening-review", review)
        database_gate()
        main.startup_check()
        nora.ok("/transactions/income", body)
        rev = nora.ok(f"/events/{opening['id']}/reverse", dict(date=str(t), reason="Correct the opening"))
        assert nora.post("/transactions/income", {**body, "reference":"GATE-2"}).status_code == 409
        nora.ok("/opening-review", {**review, "last_opening_change": rev["id"], "zero_opening": True})
        nora.ok("/transactions/income", {**body, "reference":"GATE-2"})
    finally:
        with admin_db.begin() as db:
            db.execute(text("UPDATE company_profile SET address=:address,country=:country,tax_policy_ref=:tax_policy_ref,cutover_date=:cutover_date WHERE id=1"), profile)
            for row in original:
                db.execute(text("UPDATE users SET email=:email,admin=:admin,mfa_enabled=:mfa_enabled WHERE id=:id"), dict(row))


# ---------- R09, R10, R26: authentication ----------


def mfa_user(admin_db, email):
    secret = b"0123456789abcdefghij"
    with admin_db.begin() as db:
        uid = db.scalar(text("SELECT id FROM users WHERE email=:e"), {"e": email})
        original = dict(db.execute(text("SELECT mfa_secret, mfa_enabled, mfa_last_step, mfa_recovery FROM users WHERE id=:u"), {"u": uid}).mappings().one())
        db.execute(update(users).where(users.c.id == uid).values(
            mfa_secret=seal_secret(secret, uid), mfa_enabled=True, mfa_last_step=0, mfa_recovery=[recovery_digest("AAAAAA-BBBBBB")]))
    return uid, secret, original


def test_second_factor_codes_are_consumed_atomically(accounts, admin_db):
    from backend.main import auth_row, second_factor_ok

    uid, secret, original = mfa_user(admin_db, accounts[3]["email"])
    try:
        for code in (totp(secret, now() // 30), "AAAAAA-BBBBBB"):
            with AuthSession() as a, AuthSession() as b:
                stale_a, stale_b = dict(auth_row(a, uid)), dict(auth_row(b, uid))  # both read before either writes
                first = second_factor_ok(a, stale_a, code)
                a.commit()
                second = second_factor_ok(b, stale_b, code)
                b.commit()
            assert (first, second) == (True, False), code
    finally:
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.id == uid).values(**original))


def test_known_device_is_not_locked_out_by_account_wide_attempts(client, accounts, admin_db):
    from fastapi.testclient import TestClient
    from backend.main import app

    user = accounts[1]
    assert sign_in(client, user).status_code == 200 and client.cookies.get(DEVICE)
    bucket = digest("login:" + user["email"])
    try:
        with admin_db.begin() as db:
            db.execute(text("INSERT INTO login_buckets(bucket, `window`, attempts) VALUES (:b, :w, 31) "
                            "ON DUPLICATE KEY UPDATE attempts=31"), {"b": bucket, "w": now() // 600})
        stranger = TestClient(app, base_url=ORIGIN)
        assert sign_in(stranger, user).status_code == 429
        assert sign_in(client, user).status_code == 200  # the founder's own browser still signs in
    finally:
        with admin_db.begin() as db:
            db.execute(text("DELETE FROM login_buckets"))


def test_unfamiliar_browser_under_account_load_can_complete_mfa(client, accounts, admin_db):
    from test_phase7 import csrf_headers

    account = accounts[3]
    uid, secret, original = mfa_user(admin_db, account["email"])
    try:
        with admin_db.begin() as db:
            db.execute(text("INSERT INTO login_buckets(bucket, `window`, attempts) VALUES (:b,:w,31) "
                            "ON DUPLICATE KEY UPDATE attempts=31"), {"b": digest("login:"+account["email"]), "w": now()//600})
        wrong = sign_in(client, {**account, "password": "incorrect-passphrase"})
        assert wrong.status_code == 200 and wrong.json()["mfa"]
        assert client.get(PREFIX + "/me").status_code == 401
        again = sign_in(client, account)
        assert again.json() == wrong.json()
        assert client.post(PREFIX+"/auth/mfa", json={"code": totp(secret, now()//30)}, headers=csrf_headers(client)).status_code == 200
        assert client.get(PREFIX + "/me").status_code == 200
    finally:
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.id==uid).values(**original))


def test_expired_session_denials_are_recorded_once_per_window(client, accounts, admin_db):
    user = accounts[2]
    sign_in(client, user)
    with admin_db.begin() as db:
        db.execute(update(sessions).values(seen=now() - 4000))
        before = db.scalar(text("SELECT COUNT(*) FROM audit_events WHERE action='session.denied'"))
    for _ in range(6):
        assert client.get(PREFIX + "/me").status_code == 401
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM audit_events WHERE action='session.denied'")) == before + 1


# ---------- R16: production start-up ----------


def test_production_startup_refuses_a_wrong_roster(monkeypatch):
    import backend.main as main

    monkeypatch.setattr(main, "PRODUCTION", True)
    with pytest.raises(RuntimeError) as refused:
        main.startup_check()  # the test schema holds synthetic founders, not the approved four
    assert "Refusing to start in production" in str(refused.value)
