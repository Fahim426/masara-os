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
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
ENV = os.getenv("MASARA_ENV", "development")
if ENV not in {"development", "test", "production"}:
    raise RuntimeError("Only development, test and production environments are supported")
CONFIG = json.loads((LOCAL / "private" / (ENV + "-runtime.json")).read_text())
PRODUCTION = ENV == "production"
if PRODUCTION:
    for key in ("origin", "hosts", "db_host", "db_port", "mfa_key", "auth_production", "runtime_production"):
        if not CONFIG.get(key):
            raise RuntimeError(f"Production profile is missing {key}")
    if not CONFIG["origin"].startswith("https://"):
        raise RuntimeError("Production origin must be https")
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
Session = sessionmaker(engine, expire_on_commit=False)
auth_engine = create_engine(db_url(role="auth"), pool_pre_ping=True) if "auth_" + ENV in CONFIG else engine
AuthSession = sessionmaker(auth_engine, expire_on_commit=False)


def database():
    with Session() as db:
        yield db


def auth_database():
    with AuthSession() as db:
        yield db
