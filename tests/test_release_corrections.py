"""Cross-module regressions from the independent release review, using disposable InnoDB books."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

from sqlalchemy import text

from backend.config import PREFIX
from backend.crm import today
from test_finance import books, client_and_project  # noqa: F401
from test_phase7 import B, line, owed, personal_claim
from test_rules import invoice


def test_final_cannot_predate_later_family_billing(books):
    seat, _, _, _, _ = books
    cid, _ = client_and_project(seat)
    before = (today() - timedelta(days=2)).isoformat()
    qid = seat.ok("/quotations", dict(client_id=cid, title="Q", lines=[line("Work", "1000.00")]), prefix=B)["id"]
    seat.ok(f"/quotations/{qid}/issue", {"date": before}, prefix=B)
    seat.ok(f"/quotations/{qid}/accept", dict(accepted_by_name="Client", accepted_on=before), prefix=B)
    final = invoice(seat, cid, qid, "final", "1000.00")["id"]
    advance = invoice(seat, cid, qid, "advance", "300.00")["id"]
    seat.ok(f"/invoices/{advance}/issue", {}, prefix=B)
    assert seat.post(f"/invoices/{final}/issue", {"date": before}, prefix=B).status_code == 409


def test_reference_added_after_deposit(books):
    seat, _, _, ids, _ = books
    cid, _ = client_and_project(seat)
    common = dict(client_id=cid, date=today().isoformat(), cash_account_id=ids["1010"], amount="45.00")
    first = seat.ok("/payments", common, prefix=B)
    result = seat.post("/transactions/income", dict(**common, treatment="advance", reference="BANK-45", description="Deposit"))
    assert result.status_code == 409
    seat.ok(f"/payments/{first['id']}/reverse", dict(date=str(today()), reason="Entered in finance"), prefix=B)
    seat.ok("/transactions/income", dict(**common, treatment="advance", reference="BANK-45", description="Deposit"))
    assert seat.post("/payments", common, prefix=B).status_code == 409

    prior = dict(common, date=str(today()-timedelta(days=1)), amount="46.00")
    payment = seat.ok("/payments", prior, prefix=B)
    seat.ok(f"/payments/{payment['id']}/reverse", dict(date=str(today()), reason="Cancelled today"), prefix=B)
    assert seat.post("/transactions/income", dict(**prior, treatment="advance", reference="BANK-46", description="Deposit")).status_code == 409


def test_first_statement_before_first_book_cash(books):
    seat, _, _, ids, _ = books
    end = today().replace(day=1) - timedelta(days=1)
    start = end.replace(day=1).isoformat()
    cid, _ = client_and_project(seat)
    inv = invoice(seat, cid, None, "milestone", "85.00")
    seat.ok(f"/invoices/{inv['id']}/issue", {"date": start}, prefix=B)
    seat.ok("/statements", dict(account_id=ids["1010"], reference="FIRST", start_date=start, end_date=str(end),
                                opening="0.00", closing="25.00", lines=[dict(date=start, amount="25.00")]))
    period = next(p for p in seat.data("/periods") if p["start_date"] == start)
    assert seat.post(f"/periods/{period['id']}/close", {}).status_code == 409


def test_archiving_project_preserves_posted_income(books):
    seat, _, _, _, _ = books
    cid, pid = client_and_project(seat)
    inv = invoice(seat, cid, None, "milestone", "85.00", project_id=pid)
    seat.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    url = f"/run/project-profitability?start={today()}&end={today()}"
    reports, projects = PREFIX + "/reports", PREFIX + "/projects"
    before = seat.data(url, prefix=reports)["summary"]
    assert seat.patch(f"/{pid}", {"version": 1, "archived": True}, prefix=projects).status_code == 200
    assert seat.data(url, prefix=reports)["summary"] == before


def test_selected_claim_respects_prior_payment_after_reversal(books):
    seat, amir, leila, ids, cats = books
    personal_claim(amir, seat, cats)
    uid = amir.me["id"]
    common = dict(date=str(today()), cash_account_id=ids["1010"])
    first = seat.ok("/reimbursements", dict(**common, user_id=uid, amount="50.00", reference="RB-first"))
    seat.ok(f"/events/{first['id']}/reverse", dict(date=str(today()), reason="Cancelled payment"))
    claim = owed(leila, uid)
    seat.ok("/transactions/payment", dict(**common, counterparty_id=claim["counterparty_id"], amount="100.00", reference="BANK-OA"))
    selected = dict(**common, user_id=uid, reference="RB-selected", line_ids=[claim["items"][0]["id"]])
    assert seat.post("/reimbursements", dict(**selected, amount="150.00")).status_code == 422
    seat.ok("/reimbursements", dict(**selected, amount="50.00"))
    assert owed(leila, uid)["outstanding"] == "0.00"


def test_concurrent_project_reassignment_and_issue(books, monkeypatch):
    from backend import billing

    seat, other, _, _, _ = books
    cid, pid = client_and_project(seat)
    cid2, _ = client_and_project(other)
    qid = seat.ok("/quotations", dict(client_id=cid, project_id=pid, title="Q", lines=[line("Work", "85.00")]), prefix=B)["id"]
    checked, resume = Event(), Event()
    check = billing.check_project_party

    def check_then_pause(*args, **kwargs):
        check(*args, **kwargs)
        checked.set()
        assert resume.wait(10)

    monkeypatch.setattr(billing, "check_project_party", check_then_pause)
    with ThreadPoolExecutor(2) as pool:
        issue = pool.submit(seat.post, f"/quotations/{qid}/issue", {}, prefix=B)
        assert checked.wait(10)
        move = pool.submit(other.patch, f"/{pid}", dict(client_id=cid2, version=1), prefix=PREFIX + "/projects")
        try:
            move.result(timeout=1)
        except TimeoutError:
            pass
        finally:
            resume.set()
        assert (issue.result().status_code, move.result().status_code) == (201, 409)


def test_two_cold_pdf_readers_receive_one_original(books, monkeypatch):
    from backend import billing

    seat, other, _, _, _ = books
    cid, _ = client_and_project(seat)
    inv = invoice(seat, cid, None, "milestone", "85.00")
    seat.ok(f"/invoices/{inv['id']}/issue", {}, prefix=B)
    entered, resume = Event(), Event()
    render = iter([b"%PDF-first", b"%PDF-second"])
    original = billing.cached_pdf

    def delayed(db, u, d, page):
        if u["id"] == other.me["id"]:
            entered.set()
            assert resume.wait(10)
        return original(db, u, d, page)

    monkeypatch.setattr(billing, "cached_pdf", delayed)
    monkeypatch.setattr(billing.docrender, "render_pdf", lambda page: next(render))
    url = f"/documents/{inv['id']}/pdf"
    with ThreadPoolExecutor() as pool:
        second = pool.submit(other.get, url, prefix=B)
        assert entered.wait(10)
        first = seat.get(url, prefix=B)
        resume.set()
        late = second.result()
    assert first.status_code == late.status_code == 200
    assert first.content == late.content == (billing.PDF_DIR / f"{inv['id']}.pdf").read_bytes()


def test_policy_reference_without_opening_is_insufficient(books, admin_db, monkeypatch):
    from backend import config

    seat, _, _, ids, _ = books
    monkeypatch.setattr(config, "PRODUCTION", True)
    try:
        with admin_db.begin() as db:
            db.execute(text("UPDATE company_profile SET tax_policy_ref='Test memo', cutover_date=CURRENT_DATE WHERE id=1"))
        result = seat.post("/transactions/income", dict(date=str(today()), amount="10.00", description="Consulting",
                                                       treatment="received", cash_account_id=ids["1010"]))
        assert result.status_code == 409
    finally:
        with admin_db.begin() as db:
            db.execute(text("UPDATE company_profile SET tax_policy_ref='', cutover_date=NULL WHERE id=1"))



def test_missing_event_and_closed_claim_stop_before_scan(books, monkeypatch):
    from uuid import uuid4
    from backend import crm_files
    from test_finance import F

    seat, claimant, _, _, cats = books
    req = claimant.ok("/requests", dict(title="Taxi", amount="20.00", expense_date=str(today()),
                      category_id=cats["TRAVEL"], paid_by="claimant", description="Client travel",
                      receipt_note="Photo", submit=True))
    seat.ok(f"/requests/{req['id']}/reject", dict(version=2, note="Duplicate claim"), status=200)
    scanned = []
    monkeypatch.setattr(crm_files, "scan", lambda path: scanned.append(path.name))
    for user, target, status in ((seat, "/events/2147483647/files", 404),
                                 (claimant, f"/requests/{req['id']}/files", 409)):
        result = user.c.post(F + target, content=b"receipt", headers={**user.h, "X-Filename": "receipt.txt",
                                                                    "Idempotency-Key": str(uuid4())})
        assert result.status_code == status
    assert scanned == []


def test_current_authority_after_committed_succession(books, admin_db):
    import pytest
    from sqlalchemy.exc import DBAPIError
    from backend.security import COOKIE

    seat, incoming, _, _, _ = books
    with admin_db.connect() as observer:
        assert observer.scalar(text("SELECT holder FROM finance_seat")) == seat.me["id"]
        with admin_db.begin() as transfer:
            transfer.execute(text("SELECT id FROM finance_lock WHERE id=1 FOR UPDATE"))
            transfer.execute(text("DELETE FROM sessions WHERE user_id=:id"), {"id": seat.me["id"]})
            transfer.execute(text("UPDATE finance_seat SET holder=:id"), {"id": incoming.me["id"]})
        observer.execute(text("SET @masara_session=:raw"), {"raw": seat.c.cookies[COOKIE]})
        with pytest.raises(DBAPIError, match="current signed-in finance founder"):
            observer.execute(text("CALL assert_actor(:id,TRUE,TRUE)"), {"id": seat.me["id"]})
        observer.rollback()
        observer.execute(text("SET @masara_session=:raw"), {"raw": incoming.c.cookies[COOKIE]})
        observer.execute(text("CALL assert_actor(:id,TRUE,TRUE)"), {"id": incoming.me["id"]})


def test_onboarding_serves_identity_and_denies_business_routes(client, accounts, monkeypatch):
    from backend import main
    from conftest import sign_in

    monkeypatch.setattr(main, "ONBOARDING", True)
    assert sign_in(client, accounts[1]).status_code == 200
    assert client.get(PREFIX + "/me/mfa").status_code == 200
    assert client.get(PREFIX + "/finance/events/1").status_code == 503
    assert client.post(PREFIX + "/finance/transactions/income", json={}).status_code == 503


def test_unknown_session_audits_are_bounded(client, admin_db):
    from backend.security import COOKIE

    with admin_db.connect() as db:
        before = db.scalar(text("SELECT COUNT(*) FROM audit_events WHERE action='session.denied'"))
    for value in ("synthetic-cookie-one", "synthetic-cookie-two"):
        client.cookies.set(COOKIE, value)
        assert client.get(PREFIX + "/me").status_code == 401
    with admin_db.connect() as db:
        after = db.scalar(text("SELECT COUNT(*) FROM audit_events WHERE action='session.denied'"))
    assert after - before == 1


def test_legacy_allocations_keep_date_and_actor_exceptions_visible(admin_db):
    """Run the shipped backfill and the corrective audit on private connection-local tables."""
    from importlib import import_module
    from decimal import Decimal
    from migrations.release_0012 import ADVANCE_EXCEPTIONS

    with admin_db.begin() as db:
        for name, columns in {
            "accounts": "id INT, control VARCHAR(20)",
            "finance_seat": "id INT, holder INT",
            "journal_entries": "id INT, effective_date DATE,event_id INT,posted_by INT",
            "journal_lines": "id INT,entry_id INT,account_id INT,counterparty_id INT,debit DECIMAL(18,2),credit DECIMAL(18,2)",
            "settlements": "debit_line INT,credit_line INT,amount DECIMAL(18,2),effective_date DATE,event_id INT,actor INT,created_at DATETIME,reverses INT",
        }.items():
            db.execute(text(f"CREATE TEMPORARY TABLE {name} ({columns}) ENGINE=InnoDB"))
        db.execute(text("INSERT INTO accounts VALUES (1,'advance')"))
        db.execute(text("INSERT INTO finance_seat VALUES (1,2)"))
        db.execute(text("INSERT INTO journal_entries VALUES (1,'2026-10-01',10,1),(2,'2026-11-01',20,1)"))
        db.execute(text("INSERT INTO journal_lines VALUES (1,1,1,42,45,0),(2,2,1,42,0,45)"))
        import_module("migrations.versions.0011_rule_integrity").allocate_legacy_advances(db)
        assert db.execute(text(ADVANCE_EXCEPTIONS)).one() == (1, Decimal("45.00"), 1)


def test_accept_revised_lead_quote_preserves_family_link(books):
    from uuid import uuid4

    seat, other, _, _, _ = books
    lead = other.ok("leads", {"name": "Release fixture " + uuid4().hex[:12]}, status=200, prefix=PREFIX+"/crm/")["id"]
    first = other.ok("/quotations", dict(lead_id=lead, title="Proposal", lines=[line("Work","100.00")]), prefix=B)["id"]
    seat.ok(f"/quotations/{first}/issue", {}, prefix=B)
    revised = other.ok(f"/quotations/{first}/revise", {}, prefix=B)["id"]
    seat.ok(f"/quotations/{revised}/issue", {}, prefix=B)
    accepted = seat.ok(f"/quotations/{revised}/accept", dict(accepted_by_name="Client", accepted_on=str(today()), create_project=True), prefix=B)
    assert seat.data(f"/documents/{first}", prefix=B)["client_id"] == accepted["client_id"]
    assert accepted["project_id"]


def test_manual_customer_posting_and_project_move_share_the_billing_rule(books):
    seat, other, _, ids, _ = books
    cid, project = client_and_project(seat)
    other_cid, _ = client_and_project(other)
    body = dict(date=str(today()), project_id=project, amount="10.00", reference="PROJECT-10",
                description="Consulting", treatment="received", cash_account_id=ids["1010"])
    assert seat.post("/transactions/income", dict(**body, client_id=other_cid)).status_code == 422
    event = seat.ok("/transactions/income", dict(**body, client_id=cid))
    cp = seat.data(f"/events/{event['id']}")["counterparty_id"]
    payment = dict(date=str(today()), cash_account_id=ids["1010"], amount="20.00", counterparty_id=cp)
    assert seat.post("/payments", dict(**payment, client_id=other_cid), prefix=B).status_code == 422
    assert other.patch(f"/{project}", dict(client_id=other_cid, version=1), prefix=PREFIX+"/projects").status_code == 409


def test_document_issue_rejects_wrong_journal_and_snapshot_atomically(books, admin_db, monkeypatch):
    from backend import billing

    seat, _, _, _, _ = books
    cid, _ = client_and_project(seat)
    original = invoice(seat, cid, None, "milestone", "85.00")
    seat.ok(f"/invoices/{original['id']}/issue", {}, prefix=B)
    event_id = seat.data(f"/documents/{original['id']}", prefix=B)["event_id"]
    second = invoice(seat, cid, None, "milestone", "85.00")
    url = f"/invoices/{second['id']}/issue"
    post = billing.L.post
    with monkeypatch.context() as patch:
        def wrong_link(*args, **kwargs):
            posted = post(*args, **kwargs)
            return dict(posted, id=event_id)
        patch.setattr(billing.L, "post", wrong_link)
        response = seat.post(url, {}, prefix=B)
        assert response.status_code == 409 and "own posted journal" in response.json()["detail"]
    with monkeypatch.context() as patch:
        patch.setattr(billing, "issue_digest", lambda db, snap: "0"*64)
        response = seat.post(url, {}, prefix=B)
        assert response.status_code == 409 and "snapshot" in response.json()["detail"]
    with admin_db.connect() as db:
        assert db.scalar(text("SELECT COUNT(*) FROM journal_entries")) == 1
    assert seat.data(f"/documents/{second['id']}", prefix=B)["status"] == "draft"
    seat.ok(url, {}, prefix=B)
