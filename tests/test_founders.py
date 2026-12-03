"""Founder onboarding, password change and retirement (all inside the isolated test schema)."""

from sqlalchemy import select, text
from backend.config import ORIGIN, PREFIX as P
from backend.schema import users, seat, sessions
from backend.seed import FOUNDERS, onboard
from backend.security import hasher
from conftest import sign_in


def post(c, path, body):
    me = c.get(P + "/me").json()
    return c.post(P + path, json=body, headers={"origin": ORIGIN, "x-csrf-token": me["csrf"]})


def test_onboarding_leaves_exactly_four_founders_and_one_seat(admin_db):
    """Run inside a transaction that is rolled back, so the synthetic fixtures are untouched."""
    with admin_db.connect() as c:
        t = c.begin()
        try:
            before = c.execute(select(users.c.id, users.c.active)).all()
            ids, retired = onboard(c, "Initial-Password-For-Test-1")
            rows = {r.email: r for r in c.execute(select(users))}
            active = [r for r in rows.values() if r.active]
            assert sorted(r.email for r in active) == sorted(e for e, _, _ in FOUNDERS)
            assert all(r.founder and not r.admin and r.password_initial for r in active)
            assert {r.email: r.title for r in active}["hafiz@masaraai.com"] == "Co-founder & CEO"
            assert c.scalar(select(seat.c.holder)) == ids["shahin@masaraai.com"]
            assert {i for i, _ in before} <= {r.id for r in rows.values()}  # nobody deleted
            assert set(retired) == {i for i, _ in before}
            assert not c.scalar(select(sessions.c.digest).where(sessions.c.user_id.in_(retired)).limit(1))
            # idempotent
            onboard(c, "Different-Password-Ignored-2")
            assert c.scalar(text("SELECT COUNT(*) FROM users WHERE active=1")) == 4
            assert hasher.verify(rows["shahin@masaraai.com"].password_hash, "Initial-Password-For-Test-1")
        finally:
            t.rollback()


def test_password_change_rules_and_session_revocation(client, accounts, admin_db):
    from fastapi.testclient import TestClient
    from backend.main import app

    user = accounts[2]
    with admin_db.connect() as c:
        original = c.scalar(select(users.c.password_hash).where(users.c.email == user["email"]))
    other = TestClient(app, base_url=ORIGIN)
    try:
        assert sign_in(client, user).status_code == 200
        assert sign_in(other, user).status_code == 200
        assert post(client, "/me/password", {"current": "wrong", "password": "Another-Strong-Pass-9"}).status_code == 403
        assert post(client, "/me/password", {"current": user["password"], "password": user["password"]}).status_code == 422
        assert post(client, "/me/password", {"current": user["password"], "password": "short"}).status_code == 422
        assert post(client, "/me/password", {"current": user["password"], "password": "leila-leila-leila-1"}).status_code == 422
        ok = post(client, "/me/password", {"current": user["password"], "password": "Another-Strong-Pass-9"})
        assert ok.status_code == 200
        assert client.get(P + "/me").status_code == 200  # current session survives
        assert other.get(P + "/me").status_code == 401  # every other session is revoked
        client.post(P + "/auth/logout", headers={"origin": ORIGIN, "x-csrf-token": client.get(P + "/me").json()["csrf"]})
        assert sign_in(client, user).status_code == 401
        assert sign_in(client, {**user, "password": "Another-Strong-Pass-9"}).status_code == 200
        with admin_db.connect() as c:
            assert c.scalar(text("SELECT COUNT(*) FROM audit_events WHERE action='password.changed'")) >= 1
    finally:
        other.close()
        with admin_db.begin() as c:
            c.execute(users.update().where(users.c.email == user["email"]).values(password_hash=original, password_initial=False))
            c.execute(sessions.delete())


def test_password_change_requires_authentication_and_csrf(client, accounts):
    assert client.post(P + "/me/password", json={"current": "x", "password": "Another-Strong-Pass-9"}, headers={"origin": ORIGIN}).status_code == 401
    sign_in(client, accounts[1])
    assert client.post(P + "/me/password", json={"current": accounts[1]["password"], "password": "Another-Strong-Pass-9"}, headers={"origin": ORIGIN}).status_code == 403


def test_retired_accounts_cannot_sign_in_but_keep_history(client, accounts, admin_db):
    user = accounts[3]
    sign_in(client, user)
    with admin_db.begin() as c:
        c.execute(users.update().where(users.c.email == user["email"]).values(active=False))
    try:
        assert client.get(P + "/me").status_code == 401  # live session no longer valid
        assert sign_in(client, user).status_code == 401
        with admin_db.connect() as c:
            assert c.scalar(select(users.c.id).where(users.c.email == user["email"])) is not None
    finally:
        with admin_db.begin() as c:
            c.execute(users.update().where(users.c.email == user["email"]).values(active=True))
