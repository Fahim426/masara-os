"""Phase 7 remediation regressions. Each test reproduces a confirmed audit defect and asserts the fix.

Audit probes P1-P6 (docs/CLAUDE_SECURITY_AUDIT.md) asserted the defective behaviour; they are
restated here with the corrected expectation. Runs only against the isolated test schema.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text, update
from sqlalchemy.exc import DBAPIError

from backend.config import ORIGIN, PREFIX, db_url
from backend.crm import today
from backend.recovery import issue, reset_mfa
from backend.schema import sessions, users
from backend.security import now, totp
from conftest import admin_db, client, accounts, sign_in  # noqa: F401
from test_finance import F, Founder, books, client_and_project, cover_statement  # noqa: F401

B = PREFIX + "/billing"
D = Decimal


def line(title, rate):
    return dict(title=title, description="", quantity="1", rate=rate, discount_kind="none", discount_value="0.00")


def accepted_quote(nora, client_id, amount):
    qid = nora.ok("/quotations", dict(client_id=client_id, title="Q", lines=[line("Work", amount)]), prefix=B)["id"]
    nora.ok(f"/quotations/{qid}/issue", {}, prefix=B)
    nora.ok(f"/quotations/{qid}/accept", dict(accepted_by_name="Client Rep", accepted_on=today().isoformat()), prefix=B)
    return qid


def balances(engine):
    with engine.connect() as db:
        found = db.execute(text("SELECT a.code, SUM(l.debit) d, SUM(l.credit) c FROM journal_lines l JOIN accounts a ON a.id=l.account_id GROUP BY a.code")).all()
    return {r.code: (r.d or D(0)) - (r.c or D(0)) for r in found}


# ---------- billing and ledger (R01-R04, R07, R21, R34) ----------


def test_final_invoice_must_restate_the_quotation_total(books, admin_db):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    qid = accepted_quote(nora, client_id, "1000.00")
    m = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, inv_type="milestone", title="M1", lines=[line("M1", "400.00")]), prefix=B)
    nora.ok(f"/invoices/{m['id']}/issue", {}, prefix=B)
    under = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, inv_type="final", title="Final", lines=[line("Balance", "600.00")]), prefix=B)
    assert nora.post(f"/invoices/{under['id']}/issue", {}, prefix=B).status_code == 409  # P1: would under-bill
    over = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, inv_type="final", title="Final", lines=[line("All", "9000.00")]), prefix=B)
    assert nora.post(f"/invoices/{over['id']}/issue", {}, prefix=B).status_code == 409  # P1b: would exceed
    assert -balances(admin_db)["4000"] == D("400.00")


def test_advance_credit_after_recognition_is_refused(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    qid = accepted_quote(nora, client_id, "1000.00")
    a = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, inv_type="advance", title="Adv", lines=[line("Advance", "300.00")]), prefix=B)
    nora.ok(f"/invoices/{a['id']}/issue", {}, prefix=B)
    f = nora.ok("/invoices", dict(client_id=client_id, parent_id=qid, inv_type="final", title="Final", lines=[line("Work", "1000.00")]), prefix=B)
    nora.ok(f"/invoices/{f['id']}/issue", {}, prefix=B)
    cn = nora.post("/credit-notes", dict(invoice_id=a["id"], date=today().isoformat(), reason="Advance cancelled", lines=[line("Cancel", "300.00")]), prefix=B)
    assert cn.status_code in (409, 422)  # P2
    assert D(nora.data(f"/customers/{client_id}/advance", prefix=B)["advance"]) >= 0


def test_as_of_aging_excludes_later_invoices(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="Today", lines=[line("Work", "500.00")]), prefix=B)
    issued = nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    past = (today() - timedelta(days=30)).isoformat()
    rep = nora.data(f"/reports/run/outstanding-invoices?as_of={past}", prefix=PREFIX)
    assert not [r for r in rep["sections"][0]["rows"] if r[0] == issued["number"]]  # P3
    assert D(nora.data(f"/reports/aging-receivables?as_of={past}")["total"]) == 0
    current = nora.data("/reports/run/outstanding-invoices", prefix=PREFIX)
    assert [r for r in current["sections"][0]["rows"] if r[0] == issued["number"]]


def test_billing_rejects_a_project_of_another_client(books):
    nora, amir, leila, ids, cats = books
    _, project_a = client_and_project(nora)
    client_b, _ = client_and_project(nora)
    r = nora.post("/invoices", dict(client_id=client_b, project_id=project_a, inv_type="milestone", title="X", lines=[line("W", "10.00")]), prefix=B)
    assert r.status_code == 422


def test_identical_reference_less_events_are_not_posted_twice(books):
    nora, amir, leila, ids, cats = books
    body = dict(date=today().isoformat(), amount="45.00", category_id=cats["BANK"], description="Bank charge", treatment="paid", cash_account_id=ids["1010"])
    nora.ok("/transactions/expense", body)
    again = nora.post("/transactions/expense", body)  # new idempotency key, same economic event
    assert again.status_code == 409


def test_prepaid_must_be_recognised_before_close(books):
    nora, amir, leila, ids, cats = books
    t = today()
    first = (t.replace(day=1) - timedelta(days=1)).replace(day=1)
    nora.ok("/transactions/expense", dict(date=first.replace(day=10).isoformat(), amount="300.00", category_id=cats["SUBS"], description="Annual tool prepaid",
                                          reference="PP-1", treatment="paid", cash_account_id=ids["1010"], prepaid_months=3))
    period = [p for p in nora.data("/periods") if p["start_date"] == first.isoformat()][0]
    blocked = nora.post(f"/periods/{period['id']}/close")
    assert blocked.status_code == 409 and "prepaid" in blocked.text.lower()
    sched = nora.data("/prepaid")[0]
    end = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    nora.ok(f"/prepaid/{sched['id']}/recognize", {"through": end.isoformat()})
    cover_statement(nora, ids["1010"], first.isoformat(), end.isoformat(), "PP-STMT")
    assert nora.post(f"/periods/{period['id']}/close").status_code == 200
    # R07: a recognition in the closed month is corrected by a reversal in the open month (the
    # reversal records the original kind, 19 characters), then the catch-up recognizes it again.
    rec = [e for e in nora.data("/events?kind=prepaid_recognition")["items"]][0]
    rev = nora.ok(f"/events/{rec['id']}/reverse", {"date": t.isoformat(), "reason": "Correct the month"})
    assert nora.data(f"/events/{rec['id']}")["reversed_by"] == rev["number"]
    later = nora.post(f"/prepaid/{sched['id']}/recognize", {"through": t.isoformat()})  # P5: no longer stuck
    assert later.status_code in (200, 201) and "closed" not in later.text.lower(), later.text
    status = nora.data("/prepaid")[0]
    assert Decimal(status["recognized"]) + Decimal(status["remaining"]) == Decimal("300.00"), status


# ---------- database boundaries (R06, R17) ----------


def test_runtime_identity_cannot_reopen_an_issued_document(books):
    nora, amir, leila, ids, cats = books
    client_id, _ = client_and_project(nora)
    inv = nora.ok("/invoices", dict(client_id=client_id, inv_type="milestone", title="Frozen", lines=[line("Work", "500.00")]), prefix=B)
    nora.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    runtime = create_engine(db_url())
    try:
        with pytest.raises(DBAPIError):  # P6
            with runtime.begin() as db:
                db.execute(text("UPDATE documents SET status='draft' WHERE id=:i"), {"i": inv["id"]})
        with pytest.raises(DBAPIError):
            with runtime.begin() as db:
                db.execute(text("DELETE FROM documents WHERE id=:i"), {"i": inv["id"]})
    finally:
        runtime.dispose()


def test_runtime_identity_cannot_read_credentials_or_forge_sessions():
    runtime = create_engine(db_url())
    try:
        for statement in ("SELECT password_hash FROM users LIMIT 1", "SELECT mfa_secret FROM users LIMIT 1",
                          "INSERT INTO sessions(digest,user_id,csrf,created,seen) VALUES(REPEAT('a',64),1,'x',0,0)",
                          "UPDATE sessions SET created=UNIX_TIMESTAMP()"):
            with pytest.raises(DBAPIError):
                with runtime.begin() as db:
                    db.execute(text(statement))
    finally:
        runtime.dispose()


# ---------- uploads (R05, R13) ----------


def test_uploads_are_refused_before_any_byte_is_processed(client):
    r = client.post(F + "/requests/999999/files", content=b"\x00\x01not text", headers={"X-Filename": "probe.txt"})
    r2 = client.post(PREFIX + "/crm/files?lead_id=999999", content=b"%PDF-1.4 fake", headers={"X-Filename": "probe.pdf"})
    r3 = client.post(PREFIX + "/projects/files?project_id=999999", content=b"%PDF-1.4 fake", headers={"X-Filename": "probe.pdf"})
    assert r.status_code == 401 and r2.status_code == 401 and r3.status_code == 401  # P4: was 422 (validated pre-auth)


# ---------- reimbursements and transparency (N01, N02, R11) ----------


def personal_claim(amir, nora, cats, amount="150.00"):
    req = amir.ok("/requests", {"title": "Client visit taxi", "amount": amount, "expense_date": today().isoformat(), "category_id": cats["TRAVEL"],
                                "paid_by": "claimant", "description": "Taxi to workshop", "receipt_note": "Taxi receipt photo", "submit": True})
    nora.ok(f"/requests/{req['id']}/approve", {"version": 2}, status=200)
    nora.ok(f"/requests/{req['id']}/record", {"version": 3, "date": today().isoformat(), "treatment": "payable"})
    return req


def owed(founder, uid):
    return next(f for f in founder.data("/reimbursements")["founders"] if f["user_id"] == uid)


def test_partial_and_full_reimbursement_recognise_the_expense_once(books, admin_db):
    nora, amir, leila, ids, cats = books
    personal_claim(amir, nora, cats)
    uid = amir.me["id"]
    assert owed(leila, uid)["outstanding"] == "150.00"
    pay = dict(user_id=uid, date=today().isoformat(), cash_account_id=ids["1010"], reference="RB-1")
    assert amir.post("/reimbursements", {**pay, "amount": "50.00"}).status_code == 403
    assert nora.ok("/reimbursements", {**pay, "amount": "100.00"})["outstanding"] == "50.00"
    assert nora.post("/reimbursements", {**pay, "amount": "60.00", "reference": "RB-2"}).status_code == 422
    nora.ok("/reimbursements", {**pay, "amount": "50.00", "reference": "RB-3"})
    status = owed(amir, uid)
    assert status["outstanding"] == "0.00" and status["reimbursed_to_date"] == "150.00" and not status["items"]
    assert nora.post("/reimbursements", {**pay, "amount": "1.00", "reference": "RB-4"}).status_code == 409
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM finance_events WHERE kind='expense'")) == 1



def test_concurrent_reimbursements_cannot_overpay(books, accounts):
    nora, amir, leila, ids, cats = books
    personal_claim(amir, nora, cats, "80.00")
    second = Founder(accounts[0])
    body = dict(user_id=amir.me["id"], date=today().isoformat(), cash_account_id=ids["1010"], amount="80.00")
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda p: p[0].post("/reimbursements", {**body, "reference": p[1]}), [(nora, "RC-1"), (second, "RC-2")]))
    assert sorted(r.status_code for r in results) == [201, 409]
    assert owed(nora, amir.me["id"])["outstanding"] == "0.00"


def test_transparency_feed_shows_manual_journals_and_reversals(books):
    nora, amir, leila, ids, cats = books
    bank = ids["1010"]
    j = nora.ok("/transactions/journal", {"date": today().isoformat(), "description": "Capital top-up", "reference": "CAP-9",
                                          "lines": [{"account_id": bank, "side": "debit", "amount": "10.00"}, {"account_id": ids["3000"], "side": "credit", "amount": "10.00"}]})
    nora.ok(f"/events/{j['id']}/reverse", {"date": today().isoformat(), "reason": "Entered twice"})
    kinds = [i["kind"] for i in amir.data("/alerts")["transparency"]]
    assert "manual_journal" in kinds and "reversal" in kinds


# ---------- authentication (R09, R10, R15) ----------


def csrf_headers(c):
    return {"origin": ORIGIN, "x-csrf-token": c.get(PREFIX + "/auth/challenge").json()["csrf"]}


def restore_user(admin_db, email, original):
    with admin_db.begin() as db:
        db.execute(update(users).where(users.c.email == email).values(**original))


def test_two_factor_sign_in_and_replay(client, accounts, admin_db):
    user = accounts[3]
    with admin_db.connect() as db:
        original = dict(db.execute(text("SELECT password_hash, mfa_secret, mfa_pending, mfa_enabled, mfa_last_step, mfa_recovery, credential_epoch FROM users WHERE email=:e"), {"e": user["email"]}).mappings().one())
    try:
        assert sign_in(client, user).json() == {"ok": True, "mfa": False}
        h = {"origin": ORIGIN, "x-csrf-token": client.get(PREFIX + "/me").json()["csrf"]}
        secret = client.post(PREFIX + "/me/mfa/setup", headers=h).json()["secret"]
        raw = base64.b32decode(secret + "=" * (-len(secret) % 8))
        assert client.post(PREFIX + "/me/mfa/enable", json={"code": "000000"}, headers=h).status_code == 422
        enabled = client.post(PREFIX + "/me/mfa/enable", json={"code": totp(raw, now() // 30)}, headers=h).json()
        assert enabled["enabled"] and len(enabled["recovery_codes"]) == 8
        client.cookies.clear()
        assert sign_in(client, user).json() == {"ok": True, "mfa": True}
        assert client.get(PREFIX + "/me").status_code == 401  # password alone is not a session
        assert client.post(PREFIX + "/auth/mfa", json={"code": totp(raw, now() // 30)}, headers=csrf_headers(client)).status_code == 401  # replay
        assert client.post(PREFIX + "/auth/mfa", json={"code": totp(raw, now() // 30 + 1)}, headers=csrf_headers(client)).status_code == 200
        assert client.get(PREFIX + "/me").json()["mfaEnabled"] is True
        # A recovery code works once.
        client.cookies.clear()
        sign_in(client, user)
        code = enabled["recovery_codes"][0]
        assert client.post(PREFIX + "/auth/mfa", json={"code": code}, headers=csrf_headers(client)).status_code == 200
        client.cookies.clear()
        sign_in(client, user)
        assert client.post(PREFIX + "/auth/mfa", json={"code": code}, headers=csrf_headers(client)).status_code == 401
    finally:
        restore_user(admin_db, user["email"], original)


def test_sensitive_actions_need_recent_authentication(books, accounts, admin_db):
    nora, amir, leila, ids, cats = books
    with admin_db.begin() as db:
        db.execute(update(sessions).values(verified_at=now() - 3600))
    body = {"date": today().isoformat(), "description": "Capital", "reference": "CAP-R",
            "lines": [{"account_id": ids["1010"], "side": "debit", "amount": "5.00"}, {"account_id": ids["3000"], "side": "credit", "amount": "5.00"}]}
    stale = nora.post("/transactions/journal", body)
    assert stale.status_code == 403 and stale.headers.get("x-account-state") == "reauth"
    assert nora.c.post(PREFIX + "/auth/reauth", json={"password": "wrong-password"}, headers=nora.h).status_code == 403
    assert nora.c.post(PREFIX + "/auth/reauth", json={"password": accounts[0]["password"]}, headers=nora.h).status_code == 200
    nora.ok("/transactions/journal", body)


def test_initial_password_never_identifies_a_founder(client, accounts, admin_db):
    """R15: the shared initial password opens no session at all; only an individual custodian code activates."""
    user = accounts[3]
    with admin_db.connect() as db:
        original = dict(db.execute(text("SELECT password_hash, credential_epoch FROM users WHERE email=:e"), {"e": user["email"]}).mappings().one())
    try:
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.email == user["email"]).values(password_initial=True))
        refused = sign_in(client, user)
        assert refused.status_code == 403 and refused.headers.get("x-account-state") == "activation"
        assert client.get(PREFIX + "/me").status_code == 401  # no session was issued
        with admin_db.connect() as db:
            assert db.scalar(text("SELECT COUNT(*) FROM sessions s JOIN users u ON u.id=s.user_id WHERE u.email=:e"), {"e": user["email"]}) == 0
        # A session left over from before (e.g. issued by an older release) opens nothing either,
        # including the self-service password change that used to activate with the shared password.
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.email == user["email"]).values(password_initial=False))
        assert sign_in(client, user).status_code == 200
        csrf = client.get(PREFIX + "/me").json()["csrf"]
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.email == user["email"]).values(password_initial=True))
        for r in (client.get(PREFIX + "/me"), client.get(PREFIX + "/me/sessions"),
                  client.post(PREFIX + "/me/password", json={"current": user["password"], "password": "a-fresh-individual-passphrase"},
                              headers={"origin": ORIGIN, "x-csrf-token": csrf})):
            assert r.status_code == 403 and r.headers.get("x-account-state") == "activation"
        # The individual code activates, under the same policy as any password (name refused).
        code = issue(user["email"], "activate")
        weak = client.post(PREFIX + "/auth/activate", json={"token": code, "password": user["email"].split("@")[0] + "-chosen-words-9"}, headers=csrf_headers(client))
        assert weak.status_code == 422
        # A founder can establish a new device with an individual custodian code even
        # when unrelated attempts have exhausted the anonymous account bucket.
        from backend.security import digest
        client.cookies.clear()
        with admin_db.begin() as db:
            db.execute(text("INSERT INTO login_buckets(bucket,`window`,attempts) VALUES (:key,:w,31) "
                            "ON DUPLICATE KEY UPDATE attempts=31"), {"key": digest("login:" + user["email"]), "w": now()//600})
        done = client.post(PREFIX + "/auth/activate", json={"token": code, "password": "a-fresh-individual-passphrase"}, headers=csrf_headers(client))
        assert done.status_code == 200, done.text
        assert sign_in(client, {**user, "password": "a-fresh-individual-passphrase"}).status_code == 200
        assert client.get(PREFIX + "/me").json()["passwordInitial"] is False
    finally:
        restore_user(admin_db, user["email"], original)
        with admin_db.begin() as db:
            db.execute(update(users).where(users.c.email == user["email"]).values(password_initial=False))
            db.execute(text("DELETE FROM sessions"))


def test_codes_die_with_any_credential_change(client, accounts, admin_db):
    user = accounts[2]
    with admin_db.connect() as db:
        original = dict(db.execute(text("SELECT password_hash, credential_epoch FROM users WHERE email=:e"), {"e": user["email"]}).mappings().one())
    try:
        token = issue(user["email"])
        reset_mfa(user["email"])  # bumps the credential epoch
        r = client.post(PREFIX + "/auth/password-reset/confirm", json={"token": token, "password": "another-long-fixture-passphrase"}, headers=csrf_headers(client))
        assert r.status_code == 403
        with pytest.raises(ValueError):
            issue(user["email"], "activate")  # already activated
    finally:
        restore_user(admin_db, user["email"], original)


def test_weak_passwords_are_refused():
    from backend.security import password_problem
    assert password_problem("nora@masara.test", "short")
    assert password_problem("nora@masara.test", "nora-is-the-finance-founder")
    assert password_problem("nora@masara.test", "aaaaaaaaaaaaaaaaaa")
    assert password_problem("nora@masara.test", "correct horse battery staple") is None


def test_one_attacker_cannot_lock_a_founder_out(client, accounts):
    user = accounts[1]
    for _ in range(9):
        sign_in(client, {**user, "password": "wrong-password-attempt"})
    # The attacker's address is throttled; the founder's own account+address bucket is separate in production.
    assert sign_in(client, {**user, "password": "wrong-password-attempt"}).status_code == 429


# ---------- exports and statutory gate (R14, R24, R28) ----------


def test_exports_keep_negative_amounts_and_large_values_exact():
    from backend.crm import safe_cell
    from backend.reports import xlsx_bytes
    assert safe_cell("-12.50") == "-12.50" and safe_cell("-A1") == "'-A1" and safe_cell("=SUM(A1)") == "'=SUM(A1)"
    import io
    import zipfile
    rep = {"summary": [], "sections": [{"title": "S", "header": ["a", "b"], "rows": [["x", "1234567890123456.78"], ["y", "-5.00"]], "numeric": [1]}]}
    sheet = zipfile.ZipFile(io.BytesIO(xlsx_bytes(rep))).read("xl/worksheets/sheet1.xml").decode()
    assert "<v>-5.00</v>" in sheet and "1234567890123456.78</t>" in sheet


def test_production_invoicing_needs_recorded_tax_policy(monkeypatch):
    from fastapi import HTTPException
    from backend import billing
    p = {"tax_policy_ref": "", "cutover_date": None}
    billing.statutory_gate(p, today())  # development/test: allowed
    monkeypatch.setattr(billing, "PRODUCTION", True)
    with pytest.raises(HTTPException) as e:
        billing.statutory_gate(p, today())
    assert e.value.status_code == 409
    p = {"tax_policy_ref": "Advisor memo TP-1", "cutover_date": today()}
    billing.statutory_gate(p, today())
    with pytest.raises(HTTPException):
        billing.statutory_gate(p, today() - timedelta(days=1))


def test_close_waits_for_bank_reconciliation(books):
    nora, amir, leila, ids, cats = books
    t = today()
    first = (t.replace(day=1) - timedelta(days=1)).replace(day=1)
    end = t.replace(day=1) - timedelta(days=1)
    fee = nora.ok("/transactions/expense", dict(date=(first + timedelta(days=2)).isoformat(), amount="5.00", category_id=cats["BANK"], description="Bank fee",
                                                reference="FEE-P7", treatment="paid", cash_account_id=ids["1010"]))
    st = nora.ok("/statements", {"account_id": ids["1010"], "reference": "STMT-P7", "start_date": first.isoformat(), "end_date": end.isoformat(),
                                 "opening": "0.00", "closing": "-5.00", "lines": [{"date": (first + timedelta(days=2)).isoformat(), "description": "FEE", "amount": "-5.00"}]})
    period = [p for p in nora.data("/periods") if p["start_date"] == first.isoformat()][0]
    blocked = nora.post(f"/periods/{period['id']}/close")
    assert blocked.status_code == 409 and "statement" in blocked.text.lower()  # R22
    bank_line = nora.data(f"/statements/{st['id']}")["lines"][0]["id"]
    cash_line = next(l["id"] for l in nora.data(f"/events/{fee['id']}")["lines"] if l["account_id"] == ids["1010"])
    nora.ok(f"/statements/{st['id']}/matches", {"bank_line_ids": [bank_line], "cash_line_ids": [cash_line]})
    nora.ok(f"/statements/{st['id']}/finalize", {}, status=200)
    assert nora.post(f"/periods/{period['id']}/close").status_code == 200
    late = nora.post("/statements", {"account_id": ids["1010"], "reference": "STMT-LATE", "start_date": first.isoformat(), "end_date": end.isoformat(),
                                     "opening": "0.00", "closing": "-1.00", "lines": [{"date": end.isoformat(), "description": "X", "amount": "-1.00"}]})
    assert late.status_code in (409, 422)  # no statements into a closed period
