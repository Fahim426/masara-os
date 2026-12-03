import hashlib
import hmac
import secrets
import time
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException, Request
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from .config import CONFIG, ORIGIN
from .schema import audit, limits, sessions, users, seat

hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe(32))
COOKIE = "__Secure-masara_session"


def now():
    return int(time.time())


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def record(db, action, actor=None):
    db.execute(insert(audit).values(actor=actor, action=action, time=now()))


def origin(request):
    if request.headers.get("origin") != ORIGIN:
        raise HTTPException(403, "Request origin rejected")


def challenge():
    value = f"{now()}.{secrets.token_hex(24)}"
    sig = hmac.new(CONFIG["signing"].encode(), value.encode(), "sha256").hexdigest()
    return value + "." + sig


def check_challenge(request):
    origin(request)
    token = request.headers.get("x-csrf-token", "")
    fields = token.split(".")
    if len(fields) == 3 and fields[0].isdigit() and len(fields[0]) <= 12:
        sig = hmac.new(
            CONFIG["signing"].encode(), ".".join(fields[:2]).encode(), "sha256"
        ).hexdigest()
        if (
            hmac.compare_digest(token, request.cookies.get("masara_challenge", ""))
            and hmac.compare_digest(sig, fields[2])
            and 0 <= now() - int(fields[0]) <= 300
        ):
            return
    raise HTTPException(403, "Request token expired")


def rate_limit(db, request, email):
    window = now() // 600
    db.execute(delete(limits).where(limits.c.window < window - 1))
    for value, cap in [(request.client.host, 60), (email, 8)]:
        key = digest(value)
        query = mysql_insert(limits).values(bucket=key, window=window, attempts=1)
        db.execute(query.on_duplicate_key_update(attempts=limits.c.attempts + 1))
        count = db.scalar(
            select(limits.c.attempts)
            .where(limits.c.bucket == key, limits.c.window == window)
            .with_for_update()
        )
        if count > cap:
            record(db, "login.throttled")
            db.commit()
            raise HTTPException(429, "Too many attempts. Try later.")
    db.commit()


def verify_password(encoded, password):
    try:
        return hasher.verify(encoded, password)
    except VerifyMismatchError:
        return False


def identity(db, request: Request, write=False):
    sid = digest(request.cookies.get(COOKIE, ""))
    row = (
        db.execute(
            select(users, sessions.c.csrf, sessions.c.created, sessions.c.seen)
            .join(sessions, users.c.id == sessions.c.user_id)
            .where(sessions.c.digest == sid, users.c.active == True)
            .with_for_update(of=sessions)
        )
        .mappings()
        .first()
    )
    if not row or now() - row["seen"] >= 1800 or now() - row["created"] >= 43200:
        record(db, "session.denied")
        db.commit()
        raise HTTPException(401, "Sign in required")
    if write:
        if request.headers.get("origin") != ORIGIN or not hmac.compare_digest(
            row["csrf"], request.headers.get("x-csrf-token", "")
        ):
            record(db, "csrf.denied", row["id"])
            db.commit()
            raise HTTPException(403, "Request rejected")
    db.execute(update(sessions).where(sessions.c.digest == sid).values(seen=now()))
    finance = (
        row["founder"]
        and db.scalar(select(seat.c.holder).where(seat.c.id == 1)) == row["id"]
    )
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "admin": row["admin"],
        "title": row["title"],
        "passwordInitial": bool(row["password_initial"]),
        "founder": bool(row["founder"]),
        "canReadFinance": row["founder"],
        "canWriteFinance": bool(finance),
        "csrf": row["csrf"],
    }
