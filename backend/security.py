import base64
import hashlib
import hmac
import secrets
import struct
import time
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException, Request
from sqlalchemy import delete, insert, select, text
from sqlalchemy.dialects.mysql import insert as mysql_insert
from .config import CONFIG, ORIGIN, REAUTH_SECONDS, REQUIRE_MFA, TRUSTED_PROXIES
from .schema import audit, limits, sessions, users, seat

hasher = PasswordHasher()
dummy = hasher.hash(secrets.token_urlsafe(32))
COOKIE = "__Secure-masara_session"
DEVICE = "__Secure-masara_device"
IDLE, ABSOLUTE, PENDING = 1800, 43200, 300
DEVICE_DAYS = 90
ACTIVATION_MESSAGE = ("This account is not activated yet. Use the individual activation code from your workspace "
                      "custodian on the Activate or reset page to set your own password.")


def now():
    return int(time.time())


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def record(db, action, actor=None, target="", detail=""):
    db.execute(insert(audit).values(actor=actor, action=action[:48], time=now(), target=str(target)[:64], detail=str(detail)[:255]))


def client_ip(request: Request) -> str:
    """Peer address; a forwarded address is trusted only when the peer is a configured proxy."""
    peer = request.client.host if request.client else ""
    if peer in TRUSTED_PROXIES:
        forwarded = [a.strip() for a in request.headers.get("x-forwarded-for", "").split(",") if a.strip()]
        for addr in reversed(forwarded):
            if addr not in TRUSTED_PROXIES:
                return addr
    return peer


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


def device_token(email: str) -> str:
    """Signed marker of a browser that completed a full sign-in for this account."""
    nonce = secrets.token_hex(12)
    value = f"{now()}.{nonce}"
    sig = hmac.new(CONFIG["signing"].encode(), f"device:{email}:{value}".encode(), "sha256").hexdigest()
    return f"{value}.{sig}"


def known_device(request, email: str):
    """The nonce of a valid device marker for ``email`` (issued in the last 90 days), else None."""
    fields = request.cookies.get(DEVICE, "").split(".")
    if len(fields) != 3 or not fields[0].isdigit() or now() - int(fields[0]) > DEVICE_DAYS * 86400:
        return None
    sig = hmac.new(CONFIG["signing"].encode(), f"device:{email}:{fields[0]}.{fields[1]}".encode(), "sha256").hexdigest()
    return fields[1] if hmac.compare_digest(sig, fields[2]) else None


def bump(db, value, window=None):
    """Count one attempt in the fixed ten-minute bucket ``value``; returns the count so far."""
    window = window if window is not None else now() // 600
    key = digest(value)
    query = mysql_insert(limits).values(bucket=key, window=window, attempts=1)
    db.execute(query.on_duplicate_key_update(attempts=limits.c.attempts + 1))
    return db.scalar(select(limits.c.attempts).where(limits.c.bucket == key, limits.c.window == window).with_for_update())


def rate_limit(db, request, *buckets, ip_cap=60):
    """Fixed ten-minute buckets: the client address plus each ``(key, cap)`` given.

    Login uses account+address (8) and account-wide (30) buckets, so a stranger can slow but not
    fully lock out a founder who signs in from their usual address. A bare string means (key, 8)."""
    window = now() // 600
    db.execute(delete(limits).where(limits.c.window < window - 1))
    pairs = [("ip:" + client_ip(request), ip_cap)] + [(b, 8) if isinstance(b, str) else b for b in buckets]
    for value, limit in pairs:
        count = bump(db, value, window)
        if count > limit:
            record(db, "login.throttled")
            db.commit()
            raise HTTPException(429, "Too many attempts. Try later.")
    db.commit()


def verify_password(encoded, password):
    try:
        return hasher.verify(encoded, password)
    except VerifyMismatchError:
        return False


def password_problem(email, password, current_hash=None, name=""):
    """One policy for activation, change and recovery. Returns a message or None."""
    if len(password) < 14:
        return "Use at least 14 characters"
    if len(password) > 256:
        return "Use at most 256 characters"
    lowered = password.lower()
    local = email.split("@")[0].lower()
    personal = [local] + [part for part in name.lower().replace("-", " ").split() if len(part) >= 3]
    if any(p and p in lowered for p in personal) or lowered in ("password1234", "masaraai1234") or "masara" in lowered and len(set(lowered)) < 10:
        return "The password is too easy to guess. Avoid your name, the company name and the initial password"
    if len(set(password)) < 6:
        return "Use a more varied password"
    if current_hash and verify_password(current_hash, password):
        return "Choose a password different from the current one"
    return None


class Denied(HTTPException):
    def __init__(self, status, detail, state=None):
        super().__init__(status, detail, headers={"X-Account-State": state} if state else None)


def identity(db, request: Request, write=False, allow_initial=False, fresh=False):
    """The signed-in founder for this request.

    * ``write``: requires the exact origin and the session's CSRF token.
    * A session awaiting its second factor is refused everywhere except the MFA step.
    * An account still on the shared initial password is refused everywhere (``X-Account-State:
      activation``). Knowing the shared password proves nothing about which founder is present, so
      activation happens only through an individual custodian code (``/auth/activate``).
      ``allow_initial`` is accepted for compatibility and no longer widens access.
    * ``fresh``: requires a recent sign-in or reauthentication (``X-Account-State: reauth``).
    """
    raw = request.cookies.get(COOKIE, "")
    sid = digest(raw)
    row = (
        db.execute(
            select(
                users.c.id, users.c.name, users.c.email, users.c.admin, users.c.title, users.c.password_initial,
                users.c.founder, users.c.mfa_enabled, sessions.c.csrf, sessions.c.created, sessions.c.seen,
                sessions.c.stage, sessions.c.verified_at,
            )
            .join(sessions, users.c.id == sessions.c.user_id)
            .where(sessions.c.digest == sid, users.c.active == True)
        )
        .mappings()
        .first()
    ) if raw else None
    t = now()
    if not row or t - row["seen"] >= IDLE or t - row["created"] >= ABSOLUTE or row["stage"] != "full":
        if row:
            # Only real sessions that expired or await MFA are recorded, at most once per session per
            # ten-minute window, so repeated requests cannot flood the audit log.
            if bump(db, "denied:" + sid) == 1:
                record(db, "session.denied", row["id"], f"user:{row['id']}", "session:" + sid[:16])
                db.commit()
        elif raw:
            # Unknown cookies share a bounded window regardless of cookie churn. Anonymous
            # visits do not create audit events. Never store a supplied cookie or its digest.
            if bump(db, "unknown-session:global") <= 60 and bump(db, "unknown-session:" + client_ip(request)) == 1:
                record(db, "session.denied", detail="unrecognized session")
            db.commit()
        raise HTTPException(401, "Sign in required")
    if write:
        if request.headers.get("origin") != ORIGIN or not hmac.compare_digest(
            row["csrf"], request.headers.get("x-csrf-token", "")
        ):
            record(db, "csrf.denied", row["id"], detail=request.url.path[:120])
            db.commit()
            raise HTTPException(403, "Request rejected")
    if row["password_initial"]:
        raise Denied(403, ACTIVATION_MESSAGE, "activation")
    if fresh and t - row["verified_at"] > REAUTH_SECONDS:
        raise Denied(403, "Confirm your password to continue", "reauth")
    db.execute(text("CALL touch_session(:d)"), {"d": sid})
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
        "mfaEnabled": bool(row["mfa_enabled"]),
        "mfaRequired": bool(REQUIRE_MFA and finance),
        "founder": bool(row["founder"]),
        "canReadFinance": row["founder"],
        "canWriteFinance": bool(finance),
        "csrf": row["csrf"],
    }


# ---------- two-factor (RFC 6238 TOTP, SHA-1, 30 s, 6 digits) ----------

def _box():
    return AESGCM(bytes.fromhex(CONFIG["mfa_key"]))


def seal_secret(secret: bytes, uid: int) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + _box().encrypt(nonce, secret, f"user:{uid}".encode())


def open_secret(blob: bytes, uid: int) -> bytes:
    return _box().decrypt(blob[:12], blob[12:], f"user:{uid}".encode())


def totp(secret: bytes, step: int) -> str:
    mac = hmac.new(secret, struct.pack(">Q", step), "sha1").digest()
    off = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[off:off + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def totp_step(secret: bytes, code: str, last_step: int = 0):
    """Matching time step within ±1 step that is newer than ``last_step`` (no replay), else None."""
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return None
    current = now() // 30
    for step in (current - 1, current, current + 1):
        if step > last_step and hmac.compare_digest(totp(secret, step), code):
            return step
    return None


def b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode().rstrip("=")


def recovery_digest(code: str) -> str:
    return digest("masara-recovery:" + "".join(ch for ch in code.upper() if ch.isalnum()))


def new_recovery_codes(n=8):
    codes = ["-".join(secrets.token_hex(3).upper() for _ in range(2)) for _ in range(n)]
    return codes, [recovery_digest(c) for c in codes]
