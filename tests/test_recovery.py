from sqlalchemy import select, update, text
from backend.config import ORIGIN, PREFIX as P
from backend.recovery import issue
from backend.schema import users
from conftest import sign_in


def reset(client, code, **extra):
    csrf = client.get(P + "/auth/challenge").json()["csrf"]
    return client.post(
        P + "/auth/password-reset/confirm",
        json={"token": code, "password": "new-temporary-fixture-password", **extra},
        headers={"origin": ORIGIN, "x-csrf-token": csrf},
    )


def test_reset_is_single_use_and_revokes_sessions(client, accounts, admin_db):
    user = accounts[3]
    sign_in(client, user)
    with admin_db.connect() as c:
        original = c.scalar(
            select(users.c.password_hash).where(users.c.email == user["email"])
        )
    try:
        token = issue(user["email"])
        assert reset(client, token, user_id=1).status_code == 422
        assert reset(client, token).status_code == 200
        assert reset(client, token).status_code == 403
        assert client.get(P + "/me").status_code == 401
        assert sign_in(client, user).status_code == 401
        assert (
            sign_in(
                client, {**user, "password": "new-temporary-fixture-password"}
            ).status_code
            == 200
        )
        assert not client.get(P + "/me").json()["canWriteFinance"]
    finally:
        with admin_db.begin() as c:
            c.execute(
                update(users)
                .where(users.c.email == user["email"])
                .values(password_hash=original)
            )


def test_reset_expiry(client, accounts, admin_db):
    token = issue(accounts[2]["email"])
    with admin_db.begin() as c:
        c.execute(text("UPDATE identity_tokens SET expires=0"))
    assert reset(client, token).status_code == 403


def test_revocation_is_scoped(client, accounts):
    sign_in(client, accounts[1])
    other = client.get(P + "/me/sessions").json()[0]["id"]
    client.cookies.clear()
    sign_in(client, accounts[2])
    headers = {"origin": ORIGIN, "x-csrf-token": client.get(P + "/me").json()["csrf"]}
    assert (
        client.delete(P + "/me/sessions/" + other, headers=headers).status_code == 404
    )
    own = client.get(P + "/me/sessions").json()
    assert len(own) == 1 and own[0]["current"]
    assert (
        client.delete(P + "/me/sessions/" + own[0]["id"], headers=headers).status_code
        == 200
    )
    assert client.get(P + "/me").status_code == 401
