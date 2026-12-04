"""Configuration. Development and test are local-only; production reads a private profile.

Two database identities are used by the API process:

* ``runtime_<env>``: business data. It cannot read password verifiers or two-factor secrets and
  cannot create, change or delete sessions (it may only refresh activity through a routine).
* ``auth_<env>``: sign-in, sessions, credentials and two-factor state only.

Production (``MASARA_ENV=production``) requires ``.local/private/production-runtime.json`` with
``origin`` (https://masaraai.com), ``hosts``, ``db_host``/``db_port`` and optional
``trusted_proxies``. It is never inferred from a request.
"""

import json
import os
from pathlib import Path
from sqlalchemy import URL, create_engine, event
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
ENV = os.getenv("MASARA_ENV", "development")
if ENV not in {"development", "test", "production"}:
    raise RuntimeError("Only development, test and production environments are supported")
CONFIG = json.loads((LOCAL / "private" / (ENV + "-runtime.json")).read_text())
PRODUCTION = ENV == "production"
ONBOARDING = PRODUCTION and os.environ.get("MASARA_ONBOARDING") == "1"
# Every key the running service reads. A profile missing one is refused at start-up instead of
# failing later inside a request.
REQUIRED_PRODUCTION = ("origin", "hosts", "db_host", "db_port", "signing", "mfa_key", "auth_production", "runtime_production")
if PRODUCTION:
    for key in REQUIRED_PRODUCTION:
        if not CONFIG.get(key):
            raise RuntimeError(f"Production profile is missing {key}")
    if CONFIG["origin"] != "https://masaraai.com" or "masaraai.com" not in CONFIG["hosts"]:
        raise RuntimeError("Production requires the approved HTTPS origin and host masaraai.com")
    if len(CONFIG["signing"]) < 32 or len(bytes.fromhex(CONFIG["mfa_key"])) != 32:
        raise RuntimeError("Production signing and two-factor keys must be at least 32 characters and 32 bytes")
ORIGIN = CONFIG.get("origin") or "https://127.0.0.1:" + ("8444" if ENV == "test" else "8443")
HOSTS = CONFIG.get("hosts") or ["127.0.0.1"]
TRUSTED_PROXIES = set(CONFIG.get("trusted_proxies") or [])
PREFIX = "/api/erp/v1"
DB_NAME = CONFIG.get("db_name") or "masara_phase1_" + ENV
# Two-factor is mandatory for the finance seat in production; available to everyone everywhere.
REQUIRE_MFA = PRODUCTION
REAUTH_SECONDS = 900
DOCUMENTS = LOCAL / "documents" / ENV


def db_url(migrate=False, role=None):
    role = role or ("migration" if migrate else "runtime")
    user = role + "_" + ENV
    credentials = json.loads((LOCAL / "private/config.json").read_text()) if role == "migration" else CONFIG
    if user not in credentials:
        raise RuntimeError(f"No credentials for {user}. Run scripts/local.py migrate.")
    return URL.create(
        "mysql+pymysql",
        user,
        credentials[user],
        host=CONFIG.get("db_host", "127.0.0.1"),
        port=int(CONFIG.get("db_port", 33317)),
        database=DB_NAME,
        query={"charset": "utf8mb4"},
    )


engine = create_engine(db_url(), pool_pre_ping=True)


@event.listens_for(engine, "checkin")
def _forget_session(dbapi_connection, record):
    """A pooled connection never keeps the posting session binding of an earlier request."""
    try:
        with dbapi_connection.cursor() as c:
            c.execute("SET @masara_session = NULL, @masara_snapshot = NULL")
    except Exception:
        record.invalidate()
Session = sessionmaker(engine, expire_on_commit=False)
auth_engine = create_engine(db_url(role="auth"), pool_pre_ping=True) if "auth_" + ENV in CONFIG else engine
AuthSession = sessionmaker(auth_engine, expire_on_commit=False)


def database():
    with Session() as db:
        yield db


def auth_database():
    with AuthSession() as db:
        yield db
