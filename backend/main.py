import secrets
from pathlib import Path
from urllib.parse import quote
from fastapi import FastAPI, APIRouter, Depends, Request, Response, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, delete, insert, text, update
from .config import HOSTS, ONBOARDING, PRODUCTION, ROOT, auth_database, database, PREFIX
from .schema import identity_tokens, users, sessions
from .security import (
    ACTIVATION_MESSAGE,
    COOKIE,
    DEVICE,
    DEVICE_DAYS,
    Denied,
    PENDING,
    b32,
    bump,
    challenge,
    check_challenge,
    client_ip,
    device_token,
    identity,
    known_device,
    new_recovery_codes,
    now,
    digest,
    open_secret,
    password_problem,
    rate_limit,
    record,
    recovery_digest,
    seal_secret,
    totp_step,
    verify_password,
    dummy,
    hasher,
)
from .crm import router as crm_router, overview as crm_overview
from .projects import router as projects_router, overview as projects_overview
from .finance import router as finance_router, overview as finance_overview
from .billing import router as billing_router
from .reports import router as reports_router, home_billing
from .documents import router as documents_router

ONBOARDING_API = {
    ("GET", "/me"), ("GET", "/auth/challenge"), ("POST", "/auth/activate"),
    ("POST", "/auth/password-reset/confirm"), ("POST", "/auth/login"), ("POST", "/auth/logout"),
    ("POST", "/auth/reauth"), ("POST", "/auth/mfa"), ("GET", "/me/mfa"),
    ("POST", "/me/mfa/setup"), ("POST", "/me/mfa/enable"), ("POST", "/me/password"),
    ("GET", "/billing/profile"), ("PUT", "/billing/profile"), ("GET", "/finance/accounts"),
    ("GET", "/finance/counterparties"), ("POST", "/finance/transactions/opening"),
    ("GET", "/finance/opening-review"), ("POST", "/finance/opening-review"), ("GET", "/finance/events"),
}


def startup_check():
    if not PRODUCTION:
        return
    from .config import Session
    from .readiness import blockers, host_blockers, state, MESSAGES

    with Session() as db:
        status = state(db)
    problems = [MESSAGES["roster_ok"]] if not status.get("roster_ok") else []
    if not ONBOARDING:
        problems = blockers(status)
    problems.extend(host_blockers())
    if problems:
        raise RuntimeError("Refusing to start in production: " + "; ".join(problems))


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, on_startup=[startup_check])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)
api = APIRouter(prefix=PREFIX)
opts = dict(secure=True, httponly=True, samesite="strict", path=PREFIX + "/")
APP_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
    "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; "
    "frame-src 'self'; worker-src 'none'; manifest-src 'none'"
)
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
    "X-Frame-Options": "DENY",
}
if PRODUCTION:
    SECURITY_HEADERS["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=256)


@app.middleware("http")
async def headers(req, call_next):
    path = req.url.path
    if ONBOARDING and path.startswith(PREFIX + "/") and (req.method, path[len(PREFIX):]) not in ONBOARDING_API:
        r = Response("Production onboarding is in progress", status_code=503)
    elif "service-worker" in req.headers:
        # No ERP script or path may be fetched as a service worker (register/update requests).
        r = Response(status_code=403)
    else:
        r = await call_next(req)
    for k, v in SECURITY_HEADERS.items():
        r.headers.setdefault(k, v)
    # A route may send a stricter, document-specific policy (previews); never overwrite it.
    r.headers.setdefault("Content-Security-Policy", APP_CSP)
    return r


def new_session(adb, user_id, stage="full"):
    raw, csrf = secrets.token_urlsafe(32), secrets.token_hex(32)
    t = now()
    adb.execute(
        insert(sessions).values(
            digest=digest(raw), user_id=user_id, csrf=csrf, created=t, seen=t, stage=stage,
            verified_at=t if stage == "full" else 0,
        )
    )
    return raw


def auth_row(adb, uid=None, email=None):
    stmt = select(users).where(users.c.id == uid) if uid else select(users).where(users.c.email == email)
    return adb.execute(stmt).mappings().first()


def session_row(adb, request):
    raw = request.cookies.get(COOKIE, "")
    return adb.execute(select(sessions).where(sessions.c.digest == digest(raw))).mappings().first() if raw else None


def second_factor_ok(adb, user, code):
    """TOTP (no replay) or a single-use recovery code.

    Both are consumed by one conditional UPDATE, so two concurrent requests with the same code
    cannot both succeed: only the one whose update changes the row is accepted."""
    if not code:
        return False
    secret = open_secret(user["mfa_secret"], user["id"])
    step = totp_step(secret, code, user["mfa_last_step"])
    if step:
        won = adb.execute(update(users).where(users.c.id == user["id"], users.c.mfa_last_step < step).values(mfa_last_step=step)).rowcount
        return won == 1
    d = recovery_digest(code)
    won = adb.execute(
        text("UPDATE users SET mfa_recovery = JSON_REMOVE(mfa_recovery, JSON_UNQUOTE(JSON_SEARCH(mfa_recovery, 'one', :d))) "
             "WHERE id = :u AND JSON_SEARCH(mfa_recovery, 'one', :d) IS NOT NULL"),
        {"d": d, "u": user["id"]},
    ).rowcount
    if won == 1:
        left = len(adb.scalar(select(users.c.mfa_recovery).where(users.c.id == user["id"])) or [])
        record(adb, "mfa.recovery_code.used", user["id"], f"user:{user['id']}", f"{left} left")
        return True
    return False


def remember_device(response, email):
    response.set_cookie(DEVICE, device_token(email), max_age=DEVICE_DAYS * 86400, **opts)


@api.get("/auth/challenge")
def get_challenge(response: Response):
    value = challenge()
    response.set_cookie("masara_challenge", value, max_age=300, **opts)
    return {"csrf": value}


@api.post("/auth/login")
def login(body: Login, request: Request, response: Response, db=Depends(auth_database)):
    check_challenge(request)
    email = body.email.lower().strip()
    # A browser that already completed a full sign-in for this account gets its own bucket, so a
    # stranger exhausting the account-wide bucket cannot lock the founder out of a known device.
    device = known_device(request, email)
    pair = ("login:" + email + "|" + client_ip(request), 8)
    device_limits = [("login-device:" + email + "|" + device, 8)] if device else []
    rate_limit(db, request, pair, *device_limits)
    crowded = not device and bump(db, "login:" + email) > 30
    user = db.execute(select(users).where(users.c.email == email)).mappings().first()
    if crowded and not (user and user["active"] and user["mfa_enabled"] and not user["password_initial"]):
        record(db, "login.throttled")
        db.commit()
        raise HTTPException(429, "Too many attempts. Try later.")
    valid = verify_password(user["password_hash"] if user else dummy, body.password)
    if crowded and not valid:
        # A saturated account gives no password verdict. Only the correct password creates
        # a real MFA challenge. The response and cookie shape are identical for other inputs.
        record(db, "login.throttled")
        db.commit()
        response.set_cookie(COOKIE, secrets.token_urlsafe(32), max_age=PENDING, **opts)
        response.delete_cookie("masara_challenge", **opts)
        return {"ok": True, "mfa": True}
    if not valid or not user or not user["active"]:
        record(db, "login.failed", detail=email[:120])
        db.commit()
        raise HTTPException(401, "Email or password is incorrect")
    if user["password_initial"]:
        # The shared initial password cannot identify an individual founder: no session is issued.
        record(db, "login.activation_required", user["id"], f"user:{user['id']}")
        db.commit()
        raise Denied(403, ACTIVATION_MESSAGE, "activation")
    db.execute(
        delete(sessions).where(
            (sessions.c.digest == digest(request.cookies.get(COOKIE, ""))) | (sessions.c.created <= now() - 43200)
        )
    )
    mfa = bool(user["mfa_enabled"])
    raw = new_session(db, user["id"], "mfa" if mfa else "full")
    record(db, "login.password_ok" if mfa else "login.success", user["id"])
    db.commit()
    response.set_cookie(COOKIE, raw, max_age=PENDING if mfa else 43200, **opts)
    response.delete_cookie("masara_challenge", **opts)
    if not mfa:
        remember_device(response, email)
    return {"ok": True, "mfa": mfa}


class Code(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=6, max_length=20)


@api.post("/auth/mfa")
def login_second_factor(body: Code, request: Request, response: Response, db=Depends(auth_database)):
    """Second step of sign-in. Rotates the session identifier on success."""
    check_challenge(request)
    s = session_row(db, request)
    if not s or s["stage"] != "mfa" or now() - s["created"] > PENDING:
        rate_limit(db, request, ("mfa-unverified:" + client_ip(request), 6))
        raise HTTPException(401, "The code is not valid")
    rate_limit(db, request, ("mfa:" + str(s["user_id"]), 6))
    user = auth_row(db, s["user_id"])
    if not user or not user["active"] or not second_factor_ok(db, user, body.code):
        record(db, "mfa.failed", s["user_id"])
        db.commit()
        raise HTTPException(401, "The code is not valid")
    db.execute(delete(sessions).where(sessions.c.digest == s["digest"]))
    raw = new_session(db, user["id"])
    record(db, "login.success", user["id"], detail="two-factor")
    db.commit()
    response.set_cookie(COOKIE, raw, max_age=43200, **opts)
    response.delete_cookie("masara_challenge", **opts)
    remember_device(response, user["email"])
    return {"ok": True}


@api.get("/me")
def me(request: Request, db=Depends(database)):
    user = identity(db, request, allow_initial=True)
    db.commit()
    return user


class Reauth(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=256)
    code: str = Field("", max_length=20)


@api.post("/auth/reauth")
def reauthenticate(body: Reauth, request: Request, db=Depends(auth_database)):
    """Recent-authentication step for sensitive actions (bank details, closes, reversals, journals)."""
    user = identity(db, request, True, allow_initial=True)
    rate_limit(db, request, ("reauth:" + str(user["id"]), 8))
    row = auth_row(db, user["id"])
    ok = verify_password(row["password_hash"], body.password) and (not row["mfa_enabled"] or second_factor_ok(db, row, body.code))
    if not ok:
        record(db, "reauth.failed", user["id"])
        db.commit()
        raise HTTPException(403, "The password or code is not correct")
    db.execute(update(sessions).where(sessions.c.digest == digest(request.cookies[COOKIE])).values(verified_at=now()))
    record(db, "reauth.success", user["id"])
    db.commit()
    return {"ok": True}


class Reset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=14, max_length=256)


@api.post("/auth/password-reset/confirm")
@api.post("/auth/activate")
def reset_password(body: Reset, request: Request, response: Response, db=Depends(auth_database)):
    """Redeem a custodian-issued activation or recovery code (single use, current credential epoch)."""
    check_challenge(request)
    rate_limit(db, request, ("recovery:" + client_ip(request), 8))
    owner = db.execute(
        select(users.c.email, users.c.name, users.c.password_hash)
        .join(identity_tokens, identity_tokens.c.user_id == users.c.id)
        .where(identity_tokens.c.digest == digest(body.token), identity_tokens.c.expires > now(),
               identity_tokens.c.epoch == users.c.credential_epoch, users.c.active == True)
    ).first()
    if owner is None:
        record(db, "recovery.denied")
        db.commit()
        raise HTTPException(403, "Invalid or expired code")
    problem = password_problem(owner.email, body.password, owner.password_hash, owner.name)
    if problem:
        raise HTTPException(422, problem)
    accepted = db.scalar(
        text("CALL redeem_reset(:token,:password)"),
        {"token": digest(body.token), "password": hasher.hash(body.password)},
    )
    if not accepted:
        record(db, "recovery.denied")
    db.commit()
    if not accepted:
        raise HTTPException(403, "Invalid or expired code")
    remember_device(response, owner.email)
    return {"ok": True}


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=256)


@api.post("/me/password")
def change_password(body: PasswordChange, request: Request, response: Response, db=Depends(auth_database)):
    """Change the signed-in founder's own password (also first-use activation).

    Every session of theirs, including this one, is revoked and every outstanding recovery code is
    invalidated; a fresh session is issued for this browser."""
    user = identity(db, request, True, allow_initial=True)
    rate_limit(db, request, ("password:" + user["email"], 8))
    row = auth_row(db, user["id"])
    if not verify_password(row["password_hash"], body.current):
        record(db, "password.change.denied", user["id"])
        db.commit()
        raise HTTPException(403, "The current password is incorrect")
    problem = password_problem(user["email"], body.password, row["password_hash"], row["name"])
    if problem:
        raise HTTPException(422, problem)
    changed = db.scalar(
        text("CALL change_password(:uid,:old,:new,:keep)"),
        {"uid": user["id"], "old": row["password_hash"], "new": hasher.hash(body.password), "keep": ""},
    )
    if not changed:
        db.rollback()
        raise HTTPException(409, "The password could not be changed. Try again")
    raw = new_session(db, user["id"])
    db.commit()
    response.set_cookie(COOKIE, raw, max_age=43200, **opts)
    return {"ok": True, "reload": True}


@api.get("/me/sessions")
def own_sessions(request: Request, db=Depends(auth_database)):
    user = identity(db, request, allow_initial=True)
    current = digest(request.cookies[COOKIE])
    rows = db.execute(
        select(sessions)
        .where(
            sessions.c.user_id == user["id"],
            sessions.c.stage == "full",
            sessions.c.created > now() - 43200,
            sessions.c.seen > now() - 1800,
        )
        .order_by(sessions.c.created.desc())
    ).mappings()
    result = [
        {
            "id": digest(row["digest"]),
            "current": row["digest"] == current,
            "created": row["created"],
            "seen": row["seen"],
        }
        for row in rows
    ]
    db.commit()
    return result


@api.delete("/me/sessions/{key}")
def revoke_session(key: str, request: Request, db=Depends(auth_database)):
    user = identity(db, request, True, allow_initial=True)
    owned = db.scalars(
        select(sessions.c.digest).where(sessions.c.user_id == user["id"])
    )
    sid = next((s for s in owned if digest(s) == key), None)
    if not sid:
        record(db, "session.revoke.denied", user["id"])
        db.commit()
        raise HTTPException(404, "Unknown session")
    db.execute(
        delete(sessions).where(
            sessions.c.digest == sid, sessions.c.user_id == user["id"]
        )
    )
    record(db, "session.revoked", user["id"])
    db.commit()
    return {"ok": True}


@api.post("/auth/logout")
def logout(request: Request, response: Response, db=Depends(auth_database)):
    user = identity(db, request, True, allow_initial=True)
    db.execute(
        delete(sessions).where(sessions.c.digest == digest(request.cookies[COOKIE]))
    )
    record(db, "logout", user["id"])
    db.commit()
    response.delete_cookie(COOKIE, **opts)
    response.headers["Clear-Site-Data"] = '"cache", "storage"'
    return {"ok": True}


# ---------- two-factor enrolment ----------


@api.get("/me/mfa")
def mfa_status(request: Request, db=Depends(auth_database)):
    user = identity(db, request, allow_initial=True)
    row = auth_row(db, user["id"])
    db.commit()
    return {"enabled": bool(row["mfa_enabled"]), "recovery_left": len(row["mfa_recovery"] or []), "required": user["mfaRequired"]}


@api.post("/me/mfa/setup")
def mfa_setup(request: Request, db=Depends(auth_database)):
    """Start enrolment: a new secret is held as pending until a valid code confirms it."""
    user = identity(db, request, True, fresh=True)
    secret = secrets.token_bytes(20)
    db.execute(update(users).where(users.c.id == user["id"]).values(mfa_pending=seal_secret(secret, user["id"])))
    record(db, "mfa.setup.started", user["id"])
    db.commit()
    label = quote(f"Masara OS:{user['email']}")
    return {"secret": b32(secret), "uri": f"otpauth://totp/{label}?secret={b32(secret)}&issuer=Masara%20OS&digits=6&period=30"}


@api.post("/me/mfa/enable")
def mfa_enable(body: Code, request: Request, db=Depends(auth_database)):
    user = identity(db, request, True, fresh=True)
    rate_limit(db, request, ("mfa-enable:" + str(user["id"]), 8))
    row = auth_row(db, user["id"])
    if not row["mfa_pending"]:
        raise HTTPException(409, "Start two-factor setup first")
    secret = open_secret(row["mfa_pending"], user["id"])
    step = totp_step(secret, body.code)
    if not step:
        raise HTTPException(422, "The code does not match. Check the authenticator app's clock and try again")
    codes, hashed = new_recovery_codes()
    db.execute(update(users).where(users.c.id == user["id"]).values(
        mfa_secret=seal_secret(secret, user["id"]), mfa_pending=None, mfa_enabled=True, mfa_last_step=step, mfa_recovery=hashed,
    ))
    db.execute(delete(sessions).where(sessions.c.user_id == user["id"], sessions.c.digest != digest(request.cookies[COOKIE])))
    record(db, "mfa.enabled", user["id"], f"user:{user['id']}")
    db.commit()
    return {"enabled": True, "recovery_codes": codes}


@api.post("/me/mfa/recovery-codes")
def mfa_new_codes(request: Request, db=Depends(auth_database)):
    user = identity(db, request, True, fresh=True)
    if not user["mfaEnabled"]:
        raise HTTPException(409, "Two-factor authentication is not enabled")
    codes, hashed = new_recovery_codes()
    db.execute(update(users).where(users.c.id == user["id"]).values(mfa_recovery=hashed))
    record(db, "mfa.recovery_codes.replaced", user["id"])
    db.commit()
    return {"recovery_codes": codes}


@api.post("/me/mfa/disable")
def mfa_disable(request: Request, db=Depends(auth_database)):
    user = identity(db, request, True, fresh=True)
    if user["mfaRequired"]:
        raise HTTPException(409, "Two-factor authentication is required for the finance seat")
    db.execute(update(users).where(users.c.id == user["id"]).values(
        mfa_secret=None, mfa_pending=None, mfa_enabled=False, mfa_recovery=None,
    ))
    record(db, "mfa.disabled", user["id"], f"user:{user['id']}")
    db.commit()
    return {"enabled": False}


@api.get("/dashboard")
def dashboard(request: Request, days: int = 30, db=Depends(database)):
    user = identity(db, request)
    if not user["canReadFinance"]:
        record(db, "finance.read.denied", user["id"])
        db.commit()
        raise HTTPException(403, "Founder access required")
    # Phase 4: figures come from posted journals; the demonstration snapshot is retired.
    fin = finance_overview(db, user)
    crm = crm_overview(db, user["id"], days)
    delivery = projects_overview(db, user["id"]) if user["founder"] else None
    data = dict(
        demo=False,
        period=fin["period"],
        revenue=fin["revenue"],
        expenses=fin["expenses"],
        profit=fin["profit"],
        outstanding=fin["receivables"],
        trend=[
            {"month": t["month"], "revenue": t["revenue"], "expenses": t["expenses"]}
            for t in fin["trend"]
        ],
        finance=fin,
        crm=crm,
        leads=crm["active"],
        pipeline=crm["pipeline"],
        activity=crm["activity"],
        delivery=delivery,
        billing=home_billing(db, user),
    )
    db.commit()
    return jsonable_encoder(data)


app.include_router(api)
app.include_router(crm_router)
app.include_router(projects_router)
app.include_router(finance_router)
app.include_router(billing_router)
app.include_router(reports_router)
app.include_router(documents_router)
dist = ROOT / "frontend" / "dist"
for folder in ("assets", "brand"):
    app.mount("/admin/" + folder, StaticFiles(directory=dist / folder, check_dir=False))


@app.get("/admin")
@app.get("/admin/")
def home():
    return RedirectResponse("/admin/dashboard")


@app.get("/admin/{page}")
def shell(page: str):
    if (
        page
        not in "login reset dashboard crm quotations projects workspace invoices accounts subscriptions documents reports settings".split()
    ):
        raise HTTPException(404)
    return FileResponse(dist / "index.html")
