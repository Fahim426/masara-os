import secrets
from pathlib import Path
from fastapi import FastAPI, APIRouter, Depends, Request, Response, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, delete, insert, text
from .config import ROOT, database, PREFIX
from .schema import users, sessions
from .security import (
    COOKIE,
    challenge,
    check_challenge,
    identity,
    now,
    digest,
    rate_limit,
    record,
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

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
api = APIRouter(prefix=PREFIX)
opts = dict(secure=True, httponly=True, samesite="strict", path=PREFIX + "/")


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=180)
    password: str = Field(min_length=1, max_length=256)


@app.middleware("http")
async def headers(req, call_next):
    r = await call_next(req)
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        }
    )
    return r


@api.get("/auth/challenge")
def get_challenge(response: Response):
    value = challenge()
    response.set_cookie("masara_challenge", value, max_age=300, **opts)
    return {"csrf": value}


@api.post("/auth/login")
def login(body: Login, request: Request, response: Response, db=Depends(database)):
    check_challenge(request)
    email = body.email.lower().strip()
    rate_limit(db, request, email)
    user = (
        db.execute(select(users).where(users.c.email == email).suffix_with("FOR SHARE"))
        .mappings()
        .first()
    )
    valid = verify_password(user["password_hash"] if user else dummy, body.password)
    if not valid or not user or not user["active"]:
        record(db, "login.failed")
        db.commit()
        raise HTTPException(401, "Email or password is incorrect")
    raw, csrf = secrets.token_urlsafe(32), secrets.token_hex(32)
    db.execute(
        delete(sessions).where(
            (sessions.c.digest == digest(request.cookies.get(COOKIE, "")))
            | (sessions.c.created <= now() - 43200)
        )
    )
    db.execute(
        insert(sessions).values(
            digest=digest(raw), user_id=user["id"], csrf=csrf, created=now(), seen=now()
        )
    )
    record(db, "login.success", user["id"])
    db.commit()
    response.set_cookie(COOKIE, raw, max_age=43200, **opts)
    response.delete_cookie("masara_challenge", **opts)
    return {"ok": True}


@api.get("/me")
def me(request: Request, db=Depends(database)):
    user = identity(db, request)
    db.commit()
    return user


class Reset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(min_length=14, max_length=256)


@api.post("/auth/password-reset/confirm")
def reset_password(body: Reset, request: Request, db=Depends(database)):
    check_challenge(request)
    rate_limit(db, request, "recovery:" + request.client.host)
    accepted = db.scalar(
        text("CALL redeem_reset(:token,:password)"),
        {"token": digest(body.token), "password": hasher.hash(body.password)},
    )
    if not accepted:
        record(db, "recovery.denied")
    db.commit()
    if not accepted:
        raise HTTPException(403, "Invalid or expired recovery code")
    return {"ok": True}


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=12, max_length=256)


@api.post("/me/password")
def change_password(body: PasswordChange, request: Request, db=Depends(database)):
    """Change the signed-in founder's own password; every other session of theirs is revoked."""
    user = identity(db, request, True)
    rate_limit(db, request, "password:" + user["email"])
    row = db.execute(select(users.c.password_hash).where(users.c.id == user["id"])).first()
    if not verify_password(row[0], body.current):
        record(db, "password.change.denied", user["id"])
        db.commit()
        raise HTTPException(403, "The current password is incorrect")
    if body.password == body.current:
        raise HTTPException(422, "Choose a password different from the current one")
    local = user["email"].split("@")[0].lower()
    if local in body.password.lower() or body.password.lower() in ("password1234", "masaraai1234"):
        raise HTTPException(422, "The password is too easy to guess. Avoid your name and the initial password")
    if len({c for c in body.password}) < 6:
        raise HTTPException(422, "Use a more varied password")
    changed = db.scalar(
        text("CALL change_password(:uid,:old,:new,:keep)"),
        {"uid": user["id"], "old": row[0], "new": hasher.hash(body.password), "keep": digest(request.cookies[COOKIE])},
    )
    db.commit()
    if not changed:
        raise HTTPException(409, "The password could not be changed. Try again")
    return {"ok": True}


@api.get("/me/sessions")
def own_sessions(request: Request, db=Depends(database)):
    user = identity(db, request)
    current = digest(request.cookies[COOKIE])
    rows = db.execute(
        select(sessions)
        .where(
            sessions.c.user_id == user["id"],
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
def revoke_session(key: str, request: Request, db=Depends(database)):
    user = identity(db, request, True)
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
def logout(request: Request, response: Response, db=Depends(database)):
    user = identity(db, request, True)
    db.execute(
        delete(sessions).where(sessions.c.digest == digest(request.cookies[COOKIE]))
    )
    record(db, "logout", user["id"])
    db.commit()
    response.delete_cookie(COOKIE, **opts)
    return {"ok": True}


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
