from uuid import uuid4
import pytest
from sqlalchemy import create_engine, inspect, select, update, text
from sqlalchemy.exc import DBAPIError
from backend.config import db_url, ORIGIN, PREFIX as P
from backend.schema import audit, sessions
from backend.security import COOKIE, now, digest
from conftest import sign_in


@pytest.mark.parametrize("path", ["/me", "/dashboard"])
def test_protected(client, path):
    assert client.get(P + path).status_code == 401


@pytest.mark.parametrize("index", range(4))
def test_founder_authority(client, accounts, index, admin_db):
    assert sign_in(client, accounts[index]).status_code == 200
    me = client.get(P + "/me").json()
    assert me["canReadFinance"] and me["canWriteFinance"] == (index == 0)
    assert me["admin"] == (index == 1)
    # Phase 4: a real posting command. The seat reaches validation (unknown
    # accounts, nothing written); every other founder is refused before it.
    result = client.post(
        P + "/finance/transactions/journal",
        json={"date": "2026-11-01", "description": "Authority probe", "lines": [{"account_id": 999999, "side": "debit", "amount": "1.00"}, {"account_id": 999998, "side": "credit", "amount": "1.00"}]},
        headers={"origin": ORIGIN, "x-csrf-token": me["csrf"], "Idempotency-Key": str(uuid4())},
    )
    assert result.status_code == (422 if index == 0 else 403)
    if index:
        with admin_db.connect() as c:
            assert c.scalar(
                select(audit.c.action).order_by(audit.c.id.desc()).limit(1)
            ) == "finance.write.denied"


def test_cookie_and_revocation(client, accounts, admin_db):
    response = sign_in(client, accounts[0])
    cookie = response.headers.get_list("set-cookie")[0].lower()
    assert all(
        part in cookie
        for part in ["httponly", "secure", "samesite=strict", "path=/api/erp/v1/"]
    )
    raw = client.cookies.get(COOKIE)
    with admin_db.connect() as c:
        assert c.scalar(select(sessions.c.digest)) == digest(raw)
    me = client.get(P + "/me").json()
    assert (
        client.post(
            P + "/auth/logout", headers={"origin": ORIGIN, "x-csrf-token": me["csrf"]}
        ).status_code
        == 200
    )
    assert (
        client.get(P + "/me", headers={"Cookie": COOKIE + "=" + raw}).status_code == 401
    )


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"origin": "https://other.invalid", "x-csrf-token": "wrong"},
        {"origin": ORIGIN, "x-csrf-token": "wrong"},
    ],
)
def test_session_csrf(client, accounts, headers):
    sign_in(client, accounts[1])
    assert client.post(P + "/auth/logout", headers=headers).status_code == 403


def test_login_challenge(client, accounts):
    a = accounts[0]
    assert (
        client.post(
            P + "/auth/login",
            json={"email": a["email"], "password": a["password"]},
            headers={"origin": ORIGIN},
        ).status_code
        == 403
    )


def test_login_limit(client, accounts):
    account = {**accounts[0], "password": "incorrect"}
    for _ in range(8):
        assert sign_in(client, account).status_code == 401
    assert sign_in(client, account).status_code == 429


@pytest.mark.parametrize("field,age", [("seen", 1801), ("created", 43201)])
def test_expiry(client, accounts, admin_db, field, age):
    sign_in(client, accounts[0])
    with admin_db.begin() as c:
        c.execute(update(sessions).values(**{field: now() - age}))
    assert client.get(P + "/me").status_code == 401


def test_cannot_assign_identity(client, accounts):
    assert sign_in(client, accounts[1], canWriteFinance=True).status_code == 422
    sign_in(client, accounts[1])
    for url in [
        "/admin/users/1/impersonate",
        "/admin/finance-seat",
        "/auth/password-reset/override",
    ]:
        assert client.post(P + url).status_code == 404


def test_dashboard_figures_are_live(client, accounts):
    sign_in(client, accounts[2])
    d = client.get(P + "/dashboard").json()
    assert (
        d["demo"] is False
        and d["leads"] == d["crm"]["active"]
        and d["trend"][-1]["revenue"] == d["revenue"]
        and d["outstanding"] == d["finance"]["receivables"]
    )


def test_database_boundary(admin_db):
    assert db_url().database == "masara_phase1_test"
    with create_engine(db_url()).begin() as c:
        with pytest.raises(DBAPIError):
            c.execute(text("UPDATE finance_seat SET holder=2 WHERE id=1"))


def test_migration(admin_db):
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config("alembic.ini"), "head")
    with admin_db.connect() as c:
        assert c.scalar(text("SELECT version_num FROM alembic_version")) == "0011"
        assert {
            "accounts",
            "journal_entries",
            "journal_lines",
            "periods",
            "subscriptions",
            "users",
            "finance_seat",
            "sessions",
            "audit_events",
            "demo_metrics",
            "login_buckets",
        } <= set(inspect(c).get_table_names())
        assert (
            c.scalar(text("SELECT COUNT(*) FROM users WHERE founder AND active")) == 4
        )


def test_public_namespace(client):
    for path in ["/", "/administer", "/api/other", "/admin/unknown"]:
        assert client.get(path).status_code == 404
