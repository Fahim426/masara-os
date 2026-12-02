"""Local-only configuration. Refuse remote hosts and unrecognized schemas."""

import json
import os
from pathlib import Path
from sqlalchemy import URL, create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
ENV = os.getenv("MASARA_ENV", "development")
if ENV not in {"development", "test"}:
    raise RuntimeError("Only development and test environments are supported")
CONFIG = json.loads((LOCAL / "private" / (ENV + "-runtime.json")).read_text())
ORIGIN = "https://127.0.0.1:" + ("8444" if ENV == "test" else "8443")
PREFIX = "/api/erp/v1"
DB_NAME = "masara_phase1_" + ENV


def db_url(migrate=False):
    user = ("migration_" if migrate else "runtime_") + ENV
    credentials = (
        json.loads((LOCAL / "private/config.json").read_text()) if migrate else CONFIG
    )
    return URL.create(
        "mysql+pymysql",
        user,
        credentials[user],
        host="127.0.0.1",
        port=33317,
        database=DB_NAME,
        query={"charset": "utf8mb4"},
    )


engine = create_engine(db_url(), pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def database():
    with Session() as db:
        yield db
